# RotorHazard Event Totals Exclusions

A [RotorHazard](https://github.com/RotorHazard/RotorHazard) plugin that lets you
toggle **which classes count in Event Totals** from a Settings-page panel —
practice classes, unclassified heats, anything. No core changes, no restarts to
reconfigure.

## What it does

RotorHazard's **Event Totals** (Results page) sums **every saved race in the
event** — every class, every round, plus unclassified heats. For events that
run practice heats alongside qualifying/finals, that makes Event Totals a
"whole-day workload" number instead of a competition ranking.

This plugin:

- Registers a **"Event Totals Exclusions" panel on the Settings page** with an
  *Include … in event totals* checkbox for every class.
- Toggling a checkbox takes effect **immediately** (results caches are
  rebuilt on save) — no restart.
- Excludes **unclassified heats** (class-less/orphan heats) by default.
- Keeps the panel in sync **live**: classes added, duplicated or deleted while
  the timer runs get their checkbox added/removed automatically (no restart).
- Defaults: **practice-named** classes are excluded, everything else included.
- Only affects Event Totals and class standings of the toggled classes —
  race-level and heat-level results are untouched.
- Does **not** affect FPVScores sync (it reads saved races directly, not
  leaderboards).

## Install

Copy the `event_totals_exclusions` folder into the timer's plugin directory
and restart the RotorHazard service:

```bash
scp -r event_totals_exclusions pi@<timer-ip>:/home/pi/rh-data/plugins/
ssh pi@<timer-ip> "sudo systemctl restart rotorhazard"
```

Confirm in the log:

```
Loaded external plugin 'event_totals_exclusions'
Event Totals Exclusions plugin loaded
```

## Usage

**Settings** (gear icon) → **Event Totals Exclusions** panel:

| Checkbox | Default |
|---|---|
| Include unclassified heats in event totals | off |
| Include **'Practice'** in event totals | off (practice-named) |
| Include **'Qualifiers'** / **'Semi Final'** / **'Rookie Final'** / **'Gran Final'** | on |

Tick = counts toward Event Totals, untick = excluded. Save the page to apply
(Event Totals rebuild immediately).

## Configuration

Edit the constants at the top of `event_totals_exclusions/__init__.py`:

| Constant | Default | Meaning |
|---|---|---|
| `EXCLUDED_CLASS_NAME_KEYWORDS` | `['practice']` | Class names containing any keyword (case-insensitive) default to **excluded** and are excluded even for classes created after startup (keyword fallback). |

## How it works

Two leaderboard filters on RotorHazard's public filter hooks:

- `LEADERBOARD_BUILD_CLASS` → returns an empty leaderboard for excluded classes
- `LEADERBOARD_BUILD_HEAT` → returns an empty leaderboard for unclassified heats

Plus event hooks to keep the panel in sync (`CLASS_ADD`, `CLASS_DUPLICATE`,
`CLASS_DELETE`) and an `OPTION_SET` hook that invalidates the results caches
when a toggle changes.

## Notes & limitations

- Excluded classes show **empty class standings** on the Results page (the
  class-level leaderboard is what the filter empties); per-heat/per-race
  results are still visible.
- Checkboxes for classes are registered at startup; anything created later is
  picked up live by the `CLASS_ADD` hook. Renamed classes keep their checkbox
  state (id-based) but the label updates on next restart.
- Deleting a class removes its checkbox, its stored option, and its registry
  entry, so a reused class id starts fresh.
- Cache cleanup and panel-field removal use internal APIs
  (`_racecontext.rhdata` / `_racecontext.rhui._general_settings`) since no
  public unregister API exists; all guarded — worst case a warning is logged
  and a harmless inert entry remains.

## Test

Portable smoke test (no RotorHazard server needed — stubs the server-only
imports):

```bash
python3 tests/test_plugin.py
```

## License

[License](LICENSE) — same as RotorHazard.
