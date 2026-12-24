# Sol-Ark Cloud for Home Assistant

Reads a Sol-Ark inverter through the MySolArk cloud and adds a sensor for each reading the cloud has:
grid voltage, frequency and relay, every solar string, battery and BMS, loads, generator, daily and
lifetime energy, temperatures, firmware, and the time-of-use settings. It only reads. It never changes
an inverter setting.

## Replacing HammondAutomationHub/HomeAssistant_SolArk 5.x

This is a separate implementation that uses the same `solark` domain, config entry and unique ids. The
nine original sensors keep their entity ids and history.

The Marketplace (HACS) won't replace one repository with another that has the same domain unless the
config entry is deleted first. To keep the entry, replace the files from a terminal in Home Assistant:

```
curl -fsSL https://raw.githubusercontent.com/RICKxxROLLING/ha-solark-cloud/main/install.sh | sh
```

Then restart Home Assistant. Run the same command to update. The previous version is kept in
`/config/solark-old-backup`; to go back, copy it over `/config/custom_components/solark` and restart.
Don't update the old repository in the Marketplace, because that puts its files back.

## Good to know

- The inverter reports to the cloud about every five minutes. Polling faster doesn't make data newer.
- **Grid Power Present** is on when the inverter measures at least 80 V on a grid leg. During an outage
  it can only change if the inverter still has internet. Check **Last Cloud Report** for the data's age.
- A sensor is added when the inverter first reports a value for it.
- When the cloud fails, sensors hold their last value for ten minutes and then become unavailable. They
  don't drop to zero.
- With several inverters in a plant, the details come from the first one.
- **Download diagnostics** gives every raw answer from the cloud, without account details or serials.

## Tests

`pip install pytest-homeassistant-custom-component ruff`, then `pytest` and `ruff check .`
