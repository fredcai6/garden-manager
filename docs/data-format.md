# Garden file format

A garden is a folder. Everything is YAML except photos and the cached forecast.
`garden check <folder>` validates it and explains anything wrong.

## garden.yaml

```yaml
name: Tommy's Garden
tagline: optional short line under the title
region: socal-coastal            # a file in knowledge/regions/
location:
  name: Long Beach, CA
  lat: 33.78
  lon: -118.15
  timezone: America/Los_Angeles
time_budget:
  weekly_minutes: 30             # the "usual" session
  big_session_minutes: 240       # the occasional big morning
  big_session_every_weeks: 5
areas:
  - id: bed                      # referenced by plants and plans
    name: Raised bed
    kind: bed                    # bed | pots | ground
    size_ft: [3, 8]
    grid:                        # optional; gives the bed a cell map
      cols: 3                    # columns are letters A, B, C...
      rows: 8                    # rows are numbers 1..8; row 1 is drawn at the top
      top_label: "⬆ North"
      bottom_label: "☀️ South"
    notes: free text
routines:                        # garden-wide recurring jobs, same fields as crop care
  - {key: weeding, title: Weed everything, every_days: 28, minutes: 30, why: optional}
questions:                       # open questions shown on the status page
  - "Which end of the bed is the chili in?"
# Only for demos/tests:
# freeze_today: 2027-05-15       # render as if it were this date
# weather_source: file           # never fetch; use weather/forecast.json as is
```

Cells are named column letter + row number: `A1` is the top-left cell.

## plants/<id>.yaml

One file per plant (or per group planted together, like a lettuce patch). The
file name must equal the `id`.

```yaml
id: kumquat
name: Kumquat                    # what you call it
crop: kumquat                    # a crop in the knowledge library
variety: Nagami                  # optional
area: pots
cells: [A1, B1]                  # only for areas with a grid
planted: "2023"                  # free text: a date, a year, or "?"
position_note: optional, e.g. "left blue pot by the gate"
status: struggling               # thriving | ok | watch | struggling | dormant | planned | done
summary: >
  One or two sentences: how it is right now. Rewrite this whenever the status changes.
care:                            # optional overrides of the crop's routine care
  - {key: citrus-feed, every_days: 30}
  - {key: citrus-soil-check, skip: true}
issues:
  - id: kumquat-yellowing        # unique across the garden
    title: Leaves very yellow
    opened: 2026-12-13
    status: open                 # open | resolved
    next_check: 2027-01-03       # when to look again; it becomes a task
    closed: null                 # set when resolved
    notes: free text
    suspects: [list, of, likely, causes]
    actions: [what, to, try, in, order]   # the first one is shown on the task
log:                             # append-only, oldest first. Never rewrite old entries.
  - date: 2026-12-13
    note: What you saw or did, in plain words.
    photos: [photos/2026-12-13/kumquat-1.jpg]
    status: struggling           # optional: the status at the time
    did: [citrus-soil-check]     # optional: task keys this entry completes
```

`status` meanings:

| status | when |
|---|---|
| thriving | doing great, nothing to worry about |
| ok | fine |
| watch | something is a bit off; keep looking |
| struggling | needs help now |
| dormant | resting for winter (routine care pauses) |
| planned | not in the ground yet |
| done | pulled or dead; kept for the record and hidden from the map |

## log.yaml (garden-wide log)

For things not about one plant: the drip timer, weeding, buying soil. Same
entry fields as a plant log, plus an optional `plants:` list naming the plants
it touched. Append-only.

```yaml
log:
  - date: 2026-12-13
    note: Drip timer from 5 min daily to every 3 days.
    did: [drip-winter]
    plants: [kumquat, banana]
```

## todo.yaml (one-off jobs)

```yaml
todo:
  - key: repot-citrus            # log this key in any `did:` to finish it
    title: Repot the kumquat
    why: optional explanation
    minutes: 60
    priority: 1                  # 1 soon, 2 normal, 3 nice to have
    not_before: 2027-02-20       # optional: hidden until then
    due: 2027-03-31              # optional: defaults to today once visible
    plants: [kumquat]            # optional
```

## plans/<id>.yaml

```yaml
id: 2027-spring
name: Spring–summer 2027
area: bed
status: draft                    # draft | active | archived
starts: 2027-02-15
ends: 2027-10-31
notes: free text explaining the layout
plantings:
  - crop: tomato
    variety: Sun Gold
    cells: [A1]
    source: start                # start (buy a nursery plant) | seed (start indoors) | direct (sow in the bed)
    transplant: 2027-03-15       # when it goes in the bed
    remove: 2027-06-01           # optional: when it comes out (catch crops)
    notes: optional
```

Plans produce dated steps: buying starts a week before, starting seeds
`sow_indoors_weeks` before, planting out, rough first harvest, and pulling.

## Task keys and `did:`

Every task has a key. When a log entry lists that key in `did:`, the task counts
as done:

- routine care: the crop's care key (`citrus-feed`, `tomato-tie`...). The next
  one comes due `every_days` later.
- seasonal chores: the chore key (`rose-prune`), done for this year's window.
- issue checks: `check-<issue id>`. Logging this does not close the issue; update
  the issue's `next_check`, or set `status: resolved`.
- to-dos: the to-do's key, done for good.
- routines: the routine's key; the next one comes due `every_days` later.
- plan steps: `buy-`, `sow-`, `plant-`, `pull-` followed by plan id, crop and cells,
  exactly as `garden today` prints them.

`garden keys <folder>` lists the care and chore keys.

## knowledge/

The built-in library is `garden_planner/knowledge/`. A garden can add or
override crops and regions in its own `knowledge/crops/<id>.yaml` and
`knowledge/regions/<id>.yaml`, using the same fields as the built-in files.
