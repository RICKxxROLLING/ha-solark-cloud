"""Client for the MySolArk cloud API. It only reads."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)
MAX_PARALLEL_REQUESTS = 3

_APP_SCRIPT = re.compile(r"""["'=]([^"'=\s]*/app\.[0-9a-zA-Z]+\.js)""")
_API_ROOT = re.compile(r"""VUE_APP_BASE_API\s*:\s*["'](https://[^"'/]+)""")


class SolArkError(Exception):
    """The cloud could not be read."""


class SolArkAuthError(SolArkError):
    """The cloud refused the sign-in or the token."""


async def discover_api_url(session: aiohttp.ClientSession, base_url: str) -> str | None:
    """Return the API address that the web portal itself uses."""
    base_url = base_url.rstrip("/")
    try:
        async with session.get(f"{base_url}/", timeout=TIMEOUT) as resp:
            resp.raise_for_status()
            script = _APP_SCRIPT.search(await resp.text())
        if not script:
            return None
        path = script.group(1)
        url = path if path.startswith("https://") else f"{base_url}/{path.lstrip('/')}"
        async with session.get(url, timeout=TIMEOUT) as resp:
            resp.raise_for_status()
            root = _API_ROOT.search(await resp.text())
    except (aiohttp.ClientError, TimeoutError, UnicodeDecodeError) as err:
        _LOGGER.debug("Could not look up the API address: %s", err)
        return None
    return root.group(1) if root else None


class SolArkClient:
    """Signs in and reads JSON from the cloud."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        plant_id: str,
        base_url: str,
        api_url: str,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self.plant_id = str(plant_id).strip()
        self._base_url = base_url.rstrip("/")
        self._api_url = api_url.rstrip("/")
        self._token: str | None = None
        self._token_expires = 0.0
        self._login_lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(MAX_PARALLEL_REQUESTS)

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Origin": self._base_url,
            "Referer": f"{self._base_url}/",
        }

    async def _send(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send one request and return the payload's data."""
        try:
            async with self._session.request(
                method, f"{self._api_url}{path}", timeout=TIMEOUT, **kwargs
            ) as resp:
                if resp.status in (401, 403):
                    raise SolArkAuthError(f"HTTP {resp.status} for {path}")
                if resp.status >= 400:
                    raise SolArkError(f"HTTP {resp.status} for {path}")
                payload = await resp.json(content_type=None)
        except TimeoutError as err:
            raise SolArkError(f"Timeout for {path}") from err
        except (aiohttp.ClientError, ValueError) as err:
            raise SolArkError(f"{type(err).__name__} for {path}") from err

        if not isinstance(payload, dict):
            raise SolArkError(f"Unexpected answer for {path}")
        code = payload.get("code")
        if str(code) == "401":
            raise SolArkAuthError(f"Token refused for {path}")
        if str(code) != "0":
            raise SolArkError(f"{payload.get('msg') or 'Error'} (code {code}) for {path}")
        return payload.get("data")

    async def login(self) -> None:
        """Get a new token."""
        try:
            data = await self._send(
                "POST",
                "/oauth/token",
                headers=self._headers,
                json={
                    "username": self._username,
                    "password": self._password,
                    "grant_type": "password",
                    "client_id": "csp-web",
                },
            )
        except SolArkAuthError:
            raise
        except SolArkError as err:
            # Wrong credentials come back as an API code, not as HTTP 401.
            if "(code " in str(err):
                raise SolArkAuthError(str(err)) from err
            raise
        token = data.get("access_token") if isinstance(data, dict) else None
        if not token:
            raise SolArkError("Sign-in returned no token")
        try:
            lifetime = float(data.get("expires_in") or 3600)
        except (TypeError, ValueError):
            lifetime = 3600.0
        self._token = token
        self._token_expires = time.monotonic() + max(60.0, lifetime - 60)

    async def _valid_token(self, refused: str | None = None) -> str:
        """Return a token, signing in when there is none or it was refused."""
        async with self._login_lock:
            if (
                self._token is None
                or self._token == refused
                or time.monotonic() >= self._token_expires
            ):
                await self.login()
            assert self._token is not None
            return self._token

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Read one path, signing in again once if the token was refused."""
        async with self._slots:
            token = await self._valid_token()
            for last_try in (False, True):
                try:
                    return await self._send(
                        "GET",
                        path,
                        headers={**self._headers, "Authorization": f"Bearer {token}"},
                        params=params,
                    )
                except SolArkAuthError:
                    if last_try:
                        raise
                    token = await self._valid_token(refused=token)
        raise AssertionError("unreachable")

    async def get_inverters(self) -> list[dict[str, Any]]:
        """Return the plant's inverters."""
        data = await self.get(
            f"/api/v1/plant/{self.plant_id}/inverters",
            {"page": 1, "limit": 10, "status": -1, "sn": "", "type": -2,
             "stationId": self.plant_id},
        )
        infos = data.get("infos") if isinstance(data, dict) else None
        return [i for i in infos or [] if isinstance(i, dict) and i.get("sn")]
