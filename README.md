# Proscenic Local Vacuum - Home Assistant Integration

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A Home Assistant custom integration for **local control** of Proscenic robot vacuums using the Tuya local protocol.

## Features

- 🏠 **100% Local Control** - No cloud dependency after initial setup
- 🔋 Battery level monitoring
- 🧹 Start/Pause/Return to dock commands
- 🚪 **Room cleaning** - clean one or more rooms of the saved map ([details](#room-cleaning))
- 🔲 **Zone cleaning** - clean a zone saved in the Proscenic app ([details](#zone-cleaning))
- 🔗 **Rooms followed by a zone** - the vacuum turns around on its way back to the dock instead of docking first ([details](#rooms-followed-by-a-zone))
- 🔘 One button per room and zone on the device page; rooms are discovered from the vacuum or found with a Search rooms button ([details](#room-and-zone-buttons))
- 🗺️ **Saved zones are taken over from the app** with their names, including new, deleted and renamed zones ([details](#saved-zones-from-the-app))
- 💨 Fan speed control (Gentle/Normal/Strong), also as a select on the device page
- 🔁 Cleaning passes (auto/1/2) for the room buttons ([details](#room-cleaning))
- ✏️ Renaming a room or zone button renames it in the Proscenic app too, and names changed in the app are taken over ([details](#room-and-zone-buttons))
- #️⃣ Matrix mode switch on models that support it ([details](#matrix-mode))
- 🗑️ Auto-empty setting of the dock (Off/Lite/Daily/Deep), e.g. off at night, and an **Empty dust bin** button ([details](#auto-empty-dock))
- 📊 Cleaning statistics (time, area)
- 🔧 Consumables monitoring (brushes, filter)

## Supported Devices

| Model | Status |
| ----- | ------ |
| Proscenic Q20 Plus | Tested with all features |
| Proscenic Q8 | Basic functions supported by the original project; rooms, zones and matrix mode not tested |
| Proscenic Q10 | Probably works (same Tuya data points and room command), not tested |
| Proscenic M9 | Basic functions probably work; no matrix mode, not tested |
| Proscenic Q20 (without Plus), Q30, X1 | Unknown |
| Proscenic M8 Pro, 830P, 850T and older models | Not expected to work (different protocol) |

The ratings for untested models come from published Tuya data point lists and other
projects, not from real devices. If you own one of them, a report in the issues helps,
whether it works or not.

## Requirements

- Home Assistant 2025.8 or newer

## Installation

### HACS (Recommended)

Click the button to open this repository in HACS on your Home Assistant instance, then click **Download** and restart Home Assistant:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=MrKrautee&repository=Proscenic-Local-Vacuum-for-Home-Assistant&category=integration)

Or add it manually:

1. Open HACS in Home Assistant
2. Click on "Integrations"
3. Click the three dots in the top right corner
4. Select "Custom repositories"
5. Add this repository URL: `https://github.com/MrKrautee/Proscenic-Local-Vacuum-for-Home-Assistant`
6. Select "Integration" as the category
7. Click "Add"
8. Search for "Proscenic Local" and install it
9. Restart Home Assistant

### Manual Installation

1. Download the latest release from GitHub
2. Copy `custom_components/proscenic_local_vacuum` into your Home Assistant's `custom_components` directory
3. Restart Home Assistant

## Configuration

### UI Configuration (Recommended)

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=proscenic_local_vacuum)

Or:

1. Go to **Settings** → **Devices & Services**
2. Click **+ Add Integration**
3. Search for "Proscenic Local"
4. Choose **Log in with the Proscenic app account** and follow the wizard:
   - Enter your Proscenic app credentials (email/password) and region
   - Select your vacuum from the discovered devices
   - Confirm or enter the IP address, name, protocol version and polling interval

The app credentials are only used during setup to fetch the local key; they are not stored.

Before the connection settings are shown, Home Assistant listens for Tuya devices on your network for up to 12 seconds. The devices it finds are offered in the IP address dropdown, and your vacuum is pre-selected if it was found (the IP stored in the Tuya cloud can be out of date). This requires Home Assistant to be on the same network segment as the vacuum, since discovery uses UDP broadcasts. The manual and reconfigure forms use the same scan.

### Manual Configuration

If you already have your device credentials, choose **Enter device ID and local key manually** and enter:

- **IP Address**: Your vacuum's local IP (e.g., `192.168.1.100`)
- **MAC address** (optional): Used to validate the device when its IP changes
- **Device ID**: Tuya device ID
- **Local Key**: Tuya local key
- **Name**: Display name
- **Protocol Version**: Usually `3.3` (default)
- **Polling Interval**: How often to poll status (default: 30 seconds)

### Changing settings later

- **Polling interval**: **Configure** on the integration entry.
- **IP address, local key, MAC, protocol version, name**: **Reconfigure** from the integration entry's menu.

If the vacuum's IP changes, the integration tries to rediscover it on the LAN automatically (at most every 5 minutes).

## Obtaining Device Credentials

If you need to obtain your device credentials manually:

### Using tinytuya wizard

```bash
pip install tinytuya
python -m tinytuya wizard
```

Follow the prompts to scan your network and retrieve device credentials.

## Services

The vacuum entity supports the following services:

| Service                 | Description                              |
| ----------------------- | ---------------------------------------- |
| `vacuum.start`          | Start cleaning                           |
| `vacuum.pause`          | Pause cleaning                           |
| `vacuum.return_to_base` | Return to charging dock                  |
| `vacuum.set_fan_speed`  | Set suction power (gentle/normal/strong) |
| `vacuum.send_command`   | `clean_rooms` / `clean_zone` (see below) |
| `proscenic_local_vacuum.clean_rooms` | Clean selected rooms, optionally followed by a zone |
| `proscenic_local_vacuum.clean_zone`  | Clean a zone saved in the Proscenic app |

### Room cleaning

Room cleaning sends the Tuya sweeper room command (`0x14`) on DPS 15. It was verified
on a Proscenic Q20 Plus; other models using the same protocol should work too.

Room IDs come from the map saved in the Proscenic app. To find them, start a room
clean in the app and watch DPS 15: the vacuum reports the selection as a frame like
`aa 00 04 15 01 01 02 19` (base64 `qgAEFQEBAhk=`), where the byte before the checksum
is the room ID (here `2`). With several rooms, the IDs follow the room count.

```yaml
action: proscenic_local_vacuum.clean_rooms
target:
  entity_id: vacuum.proscenic
data:
  room_ids: [2, 4]
  passes: 1
```

`passes` (1 or 2) is optional. Without it, room jobs use two passes when
[matrix mode](#matrix-mode) is on and one pass otherwise.

The room buttons use the **Cleaning passes** select: *Auto* (two passes in matrix mode,
one otherwise), *1* or *2*. Like the suction power it applies to every room button; the
choice is kept in Home Assistant and restored after a restart. The select sits in the
**Configuration** section of the device page next to **Suction power**; like all
configuration entities, both are left out of auto-generated dashboards.

### Zone cleaning

Zones saved in the Proscenic app can be cleaned by ID (command `0x4C`, verified on a
Q20 Plus with a single zone). To find a zone's ID, start it in the app and watch DPS 15:
the vacuum reports `aa 01 00 00 00 0c 4d 00 01 00 00 00 01 …`, where the four bytes
after `4d 00 01` are the zone ID (here `1`). A zone that is deleted and recreated in the
app probably gets a new ID.

```yaml
action: proscenic_local_vacuum.clean_zone
target:
  entity_id: vacuum.proscenic
data:
  zone_id: 1
```

#### Rooms followed by a zone

The app cannot clean rooms and a zone in one job. `clean_rooms` therefore accepts
`then_zone_id`: the integration polls the vacuum every 2 seconds and starts the zone the
moment the vacuum heads back to the dock, so it turns around instead of docking first.

```yaml
action: proscenic_local_vacuum.clean_rooms
target:
  entity_id: vacuum.proscenic
data:
  room_ids: [2]
  then_zone_id: 1
```

The follow-up zone is skipped if the room cleaning is paused or ends in any other way,
if it has not started within a minute, or after an hour. Any other command sent through
Home Assistant (start, pause, return, another room or zone) cancels it. A return to the
dock started from the Proscenic app cannot be told apart from a finished job, so the
zone is still cleaned in that case.

#### Room and zone buttons

Under **Configure** on the integration entry you can list your rooms and zones, one per
line in each field:

```text
2 = Kitchen
4 = Living room
```

Each room and zone gets a button on the device page that starts cleaning just that
room or zone. Changing a list reloads the integration; buttons of removed entries are
deleted.

Rooms are also **discovered automatically**: the integration asks the vacuum for its last
room selection at startup and on every status change, so any room job, from Home Assistant
or the Proscenic app, adds its rooms. Unknown rooms are added to the list as `Room <id>`
and get a button right away. Room names set in the app before are not read, but a room
**renamed in the app** while Home Assistant runs is renamed in Home Assistant too: the
vacuum pushes the new name (report `0x25`) on the persistent connection described under
[Saved zones from the app](#saved-zones-from-the-app). A differing name given to the
button in Home Assistant is dropped then.

To rename a room, rename its button (button → settings → name). The new name is sent to
the vacuum, so it shows up in the Proscenic app too, and stored in the room list under
**Configure**. Names are cut to 19 bytes (fewer characters with umlauts). Renaming under
**Configure** only changes the name in Home Assistant.

The vacuum has no local command that returns its full room list. To find all rooms at
once, press **Search rooms** (a configuration button on the device page) while the vacuum
is docked. It starts a room job for each ID from 1 upwards, one after another on a
single trip: the vacuum either accepts the room (it is added) or reports "room not
reachable" within a few seconds. The search stops after three unreachable IDs in a row
(at ID 31 at the latest), sends the vacuum back to the dock and shows the result as a
notification. Expect the vacuum to drive around a little; with six rooms the search takes
about a minute and a half. For a confirmation before it starts, add the button to a
dashboard with a tap action `confirmation`.

"Not reachable" also covers rooms behind a door that was closed during the vacuum's last
run: the map keeps the door closed until the vacuum drives there again. The search never
removes rooms; add such a room under **Configure** or search again after a full clean
with open doors. Unreachable IDs are kept out of the automatic discovery, because the
vacuum reports the last tried ID as its room selection.

To rename a room, rename its button (button → settings → name). The new name is sent to
the vacuum, so it shows up in the Proscenic app too, and stored in the room list under
**Configure**. Names are cut to 19 bytes (fewer characters with umlauts). Renaming under
**Configure** only changes the name in Home Assistant.

#### Saved zones from the app

The integration keeps a second connection to the vacuum open and listens for the messages
it sends on its own. Among them is the list of saved zones with their names (report
`0x3B`), which the vacuum sends **when the Proscenic app opens the map** and after every
zone change. It does not answer a request for the list. So to take over your zones, open
the map in the app once; from then on new, deleted and renamed zones are applied right
away: zone buttons are added, removed or renamed, and the zone list under **Configure** is
updated. The vacuum's list wins over names entered under **Configure**.

To rename a zone, rename its button like a room button. The vacuum only accepts its whole
zone list (command `0x3A`), so the integration writes back the list it received with the
one name changed. To never undo changes made in the app with an outdated list, it only
does this with a list received since the second connection was last (re)opened. Otherwise
a notification asks you to open the map in the app first, and the new name stays in Home
Assistant only until the next list arrives. Renaming was verified on a Q20 Plus.

The second connection also delivers status changes as they happen, so the state no longer
waits for the next poll.

#### Generic vacuum action

The same through the generic vacuum action:

```yaml
action: vacuum.send_command
target:
  entity_id: vacuum.proscenic
data:
  command: clean_rooms
  params:
    room_ids: [2]
    then_zone_id: 1
```

`command: clean_zone` with `params: {zone_id: 1}` works the same way.

### Matrix mode

Vacuums that report the matrix cleaning pattern (DP 146, so far only verified on the
Q20 Plus) get a **Matrix mode** switch. It is the same setting as in the Proscenic app.

How it behaves on the Q20 Plus (measured, also when started from the app):

- A room job with **one pass** is cleaned in one direction only; matrix mode has no
  effect.
- With **two passes**, the second pass runs across the first. That is why room jobs
  default to two passes while matrix mode is on (an explicit `passes` still wins).
- A saved zone is cleaned once, in one direction, even with matrix mode on.

To use it for one job only, turn it on before starting and off once the vacuum is back
on the dock. The **Suction power** select can be set the same way, for example to
`strong` for a single job:

```yaml
sequence:
  - action: switch.turn_on
    target:
      entity_id: switch.proscenic_matrix_mode
  - action: proscenic_local_vacuum.clean_rooms
    target:
      entity_id: vacuum.proscenic
    data:
      room_ids: [2]
      then_zone_id: 1
  - wait_for_trigger:
      - trigger: state
        entity_id: vacuum.proscenic
        to: docked
        for: "00:00:30"
    timeout: "02:00:00"
  - action: switch.turn_off
    target:
      entity_id: switch.proscenic_matrix_mode
```

### Auto-empty dock

Vacuums with a self-emptying dock that report the setting (DP 37, so far only verified
on the Q20 Plus) get an **Auto-empty dust bin** select in the **Configuration** section
of the device page. It is the same setting as in the Proscenic app:

| Option | The dock empties the bin   |
| ------ | -------------------------- |
| Off    | never                      |
| Lite   | after 3 cleaning runs      |
| Daily  | after 2 cleaning runs      |
| Deep   | after every cleaning run   |

The setting is global. To keep the dock quiet at night, switch it with an automation
instead of a schedule in the integration, see
[Quiet dock at night](#quiet-dock-at-night).

The **Empty dust bin** button makes the dock empty the bin right away, like the button in
the app (DP 38, verified on a Q20 Plus). The vacuum reports `collecting_dust` for about
20 seconds and turns DP 38 off again. The button is only available while the vacuum sits
in the dock (charging or charged) and greyed out otherwise.

## Entities

Entity IDs depend on the name you give the device; the examples below assume the name `Proscenic`.

| Entity                                 | Description                              |
| -------------------------------------- | ---------------------------------------- |
| `vacuum.proscenic`                     | The vacuum itself                        |
| `sensor.proscenic_battery`             | Battery percentage (0-100)               |
| `sensor.proscenic_clean_time`          | Current session cleaning time (minutes)  |
| `sensor.proscenic_clean_area`          | Current session cleaning area (m²)       |
| `sensor.proscenic_main_brush_remaining`| Main brush remaining life (hours)        |
| `sensor.proscenic_side_brush_remaining`| Side brush remaining life (hours)        |
| `sensor.proscenic_filter_remaining`    | Filter remaining life (hours)            |
| `select.proscenic_suction_power`       | Suction power (same as the fan speed)    |
| `select.proscenic_cleaning_passes`     | Passes for the room buttons (auto/1/2)   |
| `select.proscenic_auto_empty_dust_bin` | Auto-empty of the dock (if supported)    |
| `button.proscenic_empty_dust_bin`      | Empty the dust bin now (only when docked)|
| `switch.proscenic_matrix_mode`         | Matrix cleaning pattern (if supported)   |

The vacuum entity also exposes these attributes:

| Attribute    | Description                            |
| ------------ | -------------------------------------- |
| `fan_speed`  | Current suction level                  |
| `location`   | Current location (e.g., charging_base) |
| `raw_status` | Raw device status                      |

## Automation Examples

### Start cleaning when leaving home

```yaml
automation:
  - alias: "Start vacuum when leaving"
    trigger:
      - platform: state
        entity_id: person.your_name
        from: "home"
    action:
      - service: vacuum.start
        target:
          entity_id: vacuum.proscenic
```

### Return to dock at specific time

```yaml
automation:
  - alias: "Return vacuum to dock at 18:00"
    trigger:
      - platform: time
        at: "18:00:00"
    condition:
      - condition: not
        conditions:
          - condition: state
            entity_id: vacuum.proscenic
            state: "docked"
    action:
      - service: vacuum.return_to_base
        target:
          entity_id: vacuum.proscenic
```

### Notify when battery is low

```yaml
automation:
  - alias: "Vacuum battery low notification"
    trigger:
      - platform: numeric_state
        entity_id: sensor.proscenic_battery
        below: 20
    action:
      - service: notify.mobile_app
        data:
          title: "Vacuum Battery Low"
          message: "Battery is at {{ states('sensor.proscenic_battery') }}%"
```

### Clean the litter box area after the cat

Cleans the bathroom (room 2) with the criss-cross matrix pattern a few minutes after the
cat used a PetKit Pura Max 2, then the saved zone around the litter box, and turns matrix
mode off again once the vacuum is back. The trigger entity comes from the PetKit
integration; `sensor.pura_max_2_last_event` is an example, use the entity of your litter
box that changes when the cat leaves. Room jobs use two passes in matrix mode, so the
matrix pattern takes effect.

```yaml
automation:
  - alias: "Clean the litter box area after use"
    mode: single
    triggers:
      - trigger: state
        entity_id: sensor.pura_max_2_last_event
    conditions:
      - condition: state
        entity_id: vacuum.proscenic
        state: docked
    actions:
      # Give the cat time to leave and the litter box time to finish its cycle.
      - delay: "00:03:00"
      - action: switch.turn_on
        target:
          entity_id: switch.proscenic_matrix_mode
      - action: proscenic_local_vacuum.clean_rooms
        target:
          entity_id: vacuum.proscenic
        data:
          room_ids: [2]
          then_zone_id: 1
      - wait_for_trigger:
          - trigger: state
            entity_id: vacuum.proscenic
            to: docked
            for: "00:00:30"
        timeout: "02:00:00"
      - action: switch.turn_off
        target:
          entity_id: switch.proscenic_matrix_mode
```

With `mode: single`, a new visit while the vacuum is still out is ignored; Home Assistant
only notes "Already running" in the log.

### Quiet dock at night

Emptying the bin is loud. This turns auto-emptying off from 22:00 to 07:00, so the
vacuum can still clean at night (for example after the cat) without waking anyone, and
switches back to *Daily* in the morning. Pick your own times and level; conditions such
as a workday or presence sensor work as in any automation.

```yaml
automation:
  - alias: "Quiet dock at night"
    triggers:
      - trigger: time
        at: "22:00:00"
        id: night
      - trigger: time
        at: "07:00:00"
        id: morning
    actions:
      - action: select.select_option
        target:
          entity_id: select.proscenic_auto_empty_dust_bin
        data:
          option: "{{ 'off' if trigger.id == 'night' else 'daily' }}"
```

The options are `off`, `lite`, `daily` and `deep`.

## Troubleshooting

### Cannot connect to vacuum

1. Ensure your vacuum is connected to the same network as Home Assistant
2. Check that the IP address is correct
3. Verify the device ID and local key are correct
4. Try a different protocol version (3.3 is the most common; newer devices may use 3.4 or 3.5)
5. Make sure TCP port 6668 is not blocked by your firewall

### Device goes offline

Tuya devices on Wi-Fi can drop off the network intermittently. Try:

- Increasing the polling interval
- Ensuring strong WiFi signal to the vacuum
- Restarting the vacuum

### Invalid authentication

- Verify you're using the correct Proscenic app credentials
- Check that you selected the correct region

## Technical Details

- **Protocol**: Tuya Local Protocol (v3.3 by default, 3.1–3.5 selectable)
- **Communication**: TCP port 6668 for control; UDP broadcasts for LAN rediscovery
- **Polling**: Configurable (default 30 seconds), plus a persistent connection for pushed messages
- **Dependencies**: tinytuya >= 1.12.0

## Roadmap

Ideas for later versions, not implemented yet:

- **Cleaning passes for zones**: the **Cleaning passes** select should apply to zones
  too, globally like for rooms, so zone buttons and the zone after a room job follow it
  without a separate setting. To test first: whether the zone command already carries a
  pass count (possibly in its trailing bytes) and what the vacuum does with it.
- **Inclusion in the default HACS repository list.**

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Disclaimer

This integration is not affiliated with or endorsed by Proscenic. Use at your own risk.
