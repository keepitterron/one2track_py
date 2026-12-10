# One2Track GPS watches for Home Assistant

Custom integration for One2Track GPS watches and trackers. It reads your devices from the [One2Track web portal](https://www.one2trackgps.com/auth/users/sign_in) with your normal app login, so it polls the cloud every 2 minutes (backing off while the portal is unreachable).

## What you get

Every watch on your account becomes a device with:

| Entity | Notes |
| --- | --- |
| Device tracker | Position and GPS accuracy; works with zones |
| Sensors | Battery, SIM balance, last location update, last communication, signal strength, satellites, speed, altitude, steps, GPS accuracy, address, status |
| Fall detected | Binary sensor from the watch's tumble detection |
| Locate now | Button: asks the watch for a fresh position |
| Power off | Button: shuts the watch down remotely |
| Message | Notify entity: sends a text to the watch |

## Actions

All actions accept a One2Track device or any of its entities as target.

### Send a message

```yaml
action: notify.send_message
target:
  entity_id: notify.kid_watch_message
data:
  message: "Time to come home!"
```

or `one2track.send_message` with a `message` field.

### Locate now (`one2track.force_update`)

The watch normally reports its position every few minutes to save battery. This puts it in active positioning mode for about 2 minutes so it gets a fresh fix. Home Assistant polls the portal again 30 and 90 seconds later to pick up the new position. Pressing the **Locate now** button does the same.

### Power off (`one2track.power_off`)

Shuts the watch down remotely. The button is in the device's configuration section.

## Installation

With [HACS](https://hacs.xyz):

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/keepitterron/one2track_py` with category **Integration**.
3. Search for **One2Track**, download it and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → One2Track** and log in with your One2Track username and password.

Manual: copy `custom_components/one2track` into your Home Assistant `config/custom_components/` folder and restart.

## Development

```bash
pip install pytest-homeassistant-custom-component ruff
```

```bash
pytest
```

```bash
ruff check . && ruff format --check .
```

The tests run the integration inside a real Home Assistant instance with the One2Track portal mocked.

## Credits

Originally created by [vandernorth](https://github.com/vandernorth/one2track).
