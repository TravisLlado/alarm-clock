# Alarm Clock

An alarm clock that turns itself off when you get out of bed. An ESP32-C3 SuperMini plays beeps or looping nature sounds through a MAX98357A I2S amplifier and one speaker. It reads bed occupancy from the [bed occupancy sensor](https://github.com/TravisLlado/bed-occupancy) at `http://bedoccupancy.local/state`.

## Wiring

| MAX98357A | ESP32-C3 SuperMini | Notes |
|---|---|---|
| VIN | 5V | |
| GND | GND | |
| BCLK | GPIO5 | `I2S_BCLK_PIN` |
| LRC | GPIO6 | `I2S_LRCLK_PIN` |
| DIN | GPIO7 | `I2S_DOUT_PIN` |
| SD | GPIO10 | `AMP_SD_PIN`. Low shuts the amp down between alarms, so it doesn't hiss. High selects the left channel, and both channels carry the same signal. If you leave SD unconnected, set `AMP_SD_PIN` to `-1`. The board's onboard pull-up then keeps the amp on all the time |
| GAIN | not connected | Floating gives 9 dB. Tie it to GND for 12 dB or to VIN for 6 dB, if the volume range needs moving |
| Speaker +/− | speaker | 4–8 Ω |

The onboard LED (GPIO8) stays on while the alarm rings and blinks while it waits to see whether you get back in bed. GPIO2, 8 and 9 are strapping pins and aren't used for anything else.

## How an alarm goes

1. At the alarm time it reads the bed. If the bed reads empty, it doesn't ring yet (`skip_empty`). It waits as if you'd just gotten up (step 4), so if someone gets in within `away` it rings, starting from the bottom of the ramp. If the sensor can't be reached, it rings anyway.
2. It plays the alarm sound: bursts of beeps, or a looping clip such as birdsong (see [Sounds](#sounds)). The volume ramps from `start_volume` to `max_volume` over `ramp` seconds (by default 0 → 100 over 180 s), then holds.
3. **It counts people (occupied sides), not which side they're on.** When the count drops below the count at the start for `up_confirm` seconds (1 s, so two readings in a row), it goes quiet. One person getting up is enough.
4. For the next `away` seconds (15 min), if the count gets back to where it started for `back_confirm` seconds (15 s), it rings again. The ramp picks up where it left off. After 15 minutes without that, it's done.

Two people in bed, one gets up: the count goes 2 → 1 and the alarm goes quiet. If the other person then rolls onto the empty side, the count stays 1, so the alarm stays quiet. During a roll both sides can read occupied for a second or two. That's why `back_confirm` is longer than `up_confirm`.

If a second person gets into bed while it's ringing, and stays for `back_confirm`, the count it waits for goes up to 2. After `max_ring` minutes of ringing in total (30), it gives up. That covers a dead sensor or an empty house.

Volume is 0–100 on a perceptual scale. Amplitude follows the square of the volume, so 50 is about a quarter of full amplitude (−12 dB), and the ramp sounds more even than a linear one.

## Console (web + USB serial)

Open **http://alarmclock.local/** (or the IP printed at boot) for the [WebConsole](https://github.com/TravisLlado/WebConsole) terminal. The same commands work over USB serial (`pio device monitor`).

| Command | What it does |
|---|---|
| `status` | Time, timezone, alarm state, next alarm |
| `alarms` | List alarms |
| `alarm add <HH:MM> [days]` | Add an alarm. Days: `daily` (default), `weekdays`, `weekends`, `once`, or a list like `mon,wed,fri` or `mon-thu,sat` |
| `alarm del <n>` | Remove an added alarm |
| `alarm on <n>` / `alarm off <n>` | Turn an alarm on or off |
| `skip` | Skip the next alarm only. Whatever would go off then stays quiet, and the schedule carries on as usual after it |
| `unskip` | Undo `skip` |
| `debug` | What happened with the last alarm, and why (see [Debug record](#debug-record)) |
| `debug next` | The record so far for the upcoming alarm |
| `settings` | List the adjustable settings. `*` marks ones changed from the default |
| `set <name> <value>` | Change a setting, e.g. `set ramp 90`, `set sound birds` |
| `sounds` | List the alarm sounds and which one is selected |
| `defaults` | Put every setting back to its `config.h` default |
| `ring` | Start an alarm now, with the full ramp and bed logic |
| `test [volume] [seconds]` | Play the sound at a fixed volume (default `max_volume`, 3 s) |
| `stop` | Stop the alarm or the test |

A `once` alarm fires at the next occurrence of its time and then turns itself off. Skipping a `once` alarm uses it up the same way.

`skip` remembers the time of the next alarm, so adding an earlier alarm afterward doesn't move the skip. Only one alarm can be skipped at a time. It's saved to flash, so a reboot doesn't undo it. `status` and `alarms` show what's skipped, and the next alarm shown is the one after it. It stays in the list so you can turn it back on.

A status line prints every minute while idle and every 5 s while an alarm is going, with the bed as `occupied`, `unoccupied` or `DISCONNECTED` (no current reading). During an alarm it adds a count: `bed: occupied (1/2)` means one person in bed out of the two it's waiting for.

### Settings

| Name | Default | Meaning |
|---|---|---|
| `start_volume` | 0 % | Volume when an alarm starts |
| `max_volume` | 100 % | Volume at the end of the ramp |
| `ramp` | 180 s | Time from start to max volume |
| `sound` | sine | `sine` or `square` beeps, or a clip: `birds`, `brook`, `forest`, or any WAV you add |
| `freq` | 1000 Hz | Beep pitch (tones only) |
| `beep` | 100 ms | Length of each beep (tones only) |
| `gap` | 100 ms | Silence between beeps in a burst (tones only) |
| `beeps` | 4 | Beeps per burst (tones only) |
| `pause` | 500 ms | Silence after each burst (tones only) |
| `away` | 900 s | After getting up, it rings again if you're back in bed within this |
| `up_confirm` | 1 s | Fewer in bed for this long counts as getting up |
| `back_confirm` | 15 s | Back in bed for this long and it rings again |
| `max_ring` | 30 min | Give up after this much ringing in total (0 = never) |
| `skip_empty` | on | If the bed is empty at alarm time, wait up to `away` for someone to get in before ringing |

### Debug record

The clock keeps a record of the next scheduled alarm from the moment it becomes the next one until it's over. When that alarm is over, its record becomes the "last alarm" record and a new record starts. `debug` prints the last one. It's never printed otherwise. A record holds up to 40 timestamped entries:

- schedule changes before the alarm (`alarm on/off/add/del`, `skip`, `set ...`) and every other console command that changes state
- reboots, with the reset reason (power on, crash, watchdog, brownout, ...) and when the loop was last running before the reboot. A reboot after the alarm's minute shows as `MISSED`
- Wi-Fi drops, the daily NTP sync and how far it moved the clock, and minutes the clock skipped over
- at the alarm's minute: how late it was checked, and for each alarm set for that time whether it was due, turned off, not set for today, skipped, or blocked by the refire guard
- the settings in force, the bed reading at alarm time (or why there wasn't one), and the decision: ring, or wait because the bed was empty
- every change in the bed count, bed-sensor outages, the baseline, each "got up" or "back in bed" decision and each one that didn't last long enough, the volume at each point, and when the ramp reached full volume
- the outcome: how long it rang, the loudest it got, and why it ended (`NEVER RANG`, `MISSED`, `SKIPPED`, `INTERRUPTED`, ...)

Both records are saved to flash, so they survive reboots and power loss. While an alarm is going, saves happen at most every 5 s, so a crash loses only the last few seconds. Once a record is full, each new entry replaces the last one, so the record keeps the most recent entry. `boot +N s` marks entries from before the clock was set.

## Sounds

`sine` and `square` are generated tones, played as bursts of beeps shaped by `freq`, `beep`, `gap`, `beeps` and `pause`. Every other sound is a clip compiled into the firmware from a WAV file in `sounds/`. A clip loops continuously for as long as the alarm rings, and the beep settings don't apply to it.

| Clip | Length | What it is |
|---|---|---|
| `birds` | 12 s | Four birds at different distances (chirps, a trill, a whistle, a warble) over a faint breeze |
| `brook` | 8 s | Running water: a broadband rush plus a scatter of bubbles |
| `forest` | 12 s | A brook with birds over it |

`tools/make_sounds.py` synthesizes all three from scratch, with no samples, so there's nothing to license. They're built to loop without a seam. The script uses fixed seeds, so re-running it gives the same files. Change a seed for a different take. Preview a clip on a Mac with `afplay sounds/birds.wav`.

### Adding your own

Drop a WAV into `sounds/` and rebuild. `sounds/rain.wav` becomes `set sound rain`. Names can use a–z, 0–9, `_` and `-`. Delete a file to remove its sound. If the selected sound is removed, the setting falls back to `DEFAULT_SOUND` in `config.h`.

`tools/embed_sounds.py` runs before every build. It regenerates `src/generated/clips.cpp` (not committed) only when a WAV has changed. It accepts any sample rate, any channel count, and 8/16/24/32-bit PCM or 32-bit float. Each file is:

- mixed down to mono
- resampled to the firmware's 16 kHz, so anything above 8 kHz is lost
- given a 20 ms crossfade from its end into its start, so the loop doesn't click
- normalized to full scale. `volume` sets the level from there

Each second of audio costs 32 KB of flash. The firmware uses a single 3 MB app partition (`huge_app.csv`, no OTA slot), and about 1 MB of it is free for more clips. A clip that loops naturally works best: steady ambience, or a recording that starts and ends in quiet.

## Alarms in config.h

Built-in alarms are in `BUILTIN_ALARMS` in `src/config.h`:

```cpp
constexpr AlarmDef BUILTIN_ALARMS[] = {
  {6, 0, WEEKDAYS},
  {7, 0, WEEKENDS},
};
```

Days combine with `|`, e.g. `MON | WED | FRI`. Built-ins can be turned off and on from the console but not removed. Alarms added from the console are stored separately, up to `MAX_USER_ALARMS` (10). Everything is saved to flash (NVS) and survives reboots and reflashing. If you edit `BUILTIN_ALARMS`, every built-in starts out on again after flashing.

The defaults for every setting are in `src/config.h` too. A value set from the console overrides its default until you run `defaults`.

## Clock

There's no battery-backed clock. At boot it joins Wi-Fi and looks up its location from its public IP (ip-api.com, same as the blinds controller). It uses the location's timezone to pick POSIX TZ rules from the table in `src/WebInfo.cpp`, then sets the clock from NTP (`pool.ntp.org`, `time.nist.gov`). If the lookup fails, or the timezone isn't in the table, it uses `TIMEZONE_POSIX` from `config.h` (US Pacific). DST is handled onboard from the TZ rules.

Boot waits until the first NTP sync succeeds. After that, alarms keep working without Wi-Fi; only the bed sensor and the console need it. It re-syncs every night at 02:00, but never while an alarm is going. On the night DST ends, an alarm in the repeated hour fires once.

## Build & flash

Wi-Fi credentials come from the shared `credentials.h`, found through the `CREDENTIALS_INCLUDE` environment variable (same setup as the blinds and bed occupancy projects).

```sh
pio run -t upload
pio device monitor
```

The partition table is `huge_app.csv`: one 3 MB app slot and no OTA. NVS sits at the same offset as in the default table, so settings and alarms survive the switch. An earlier saved `wave` setting carries over to `sound`.
