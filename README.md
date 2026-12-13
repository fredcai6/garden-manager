# garden-manager 🍅🌶️🌿

A cheerful status page and planner for a small home garden: a raised bed, a few
pots, a rose or two. You keep a short note per plant in plain text files, and the
garden-manager turns them into:

- **a status page** showing what's in the ground, how each plant is doing, what
  needs some love, and the week's weather
- **a "how much time have you got?" page** with plans for a quick 15-minute
  check-in, your usual half hour, or a big morning, built from the plants'
  needs, open problems, the season and the forecast
- **a season page** with your bed plan on a grid, the dated steps (buy starts,
  plant out, first harvest), and a month-by-month calendar for your region

Every plant gets a little character whose face shows how it's doing: grinning
when it's thriving, worried when it's struggling, snoozing when it's dormant.

There's no database and no server. A garden is a folder of YAML files, and the
site is static HTML with no JavaScript. Chat assistants (or people) edit the
files, and `garden build` turns them into a website.

**Demo:** https://fredcai6.github.io/garden-manager/ shows `examples/demo-garden/`, a made-up garden that is also the test fixture. Republish it with `scripts/publish-demo.sh`.

## Quick start

```bash
uv sync
uv run garden check examples/demo-garden        # validate the files
uv run garden today examples/demo-garden --minutes 30
uv run garden build examples/demo-garden --out site/demo
open site/demo/index.html
```

## Your own garden

Keep your garden in its own folder, ideally its own (private) repo, and point
the tool at it:

```
my-garden/
  garden.yaml            where it is, your time budget, beds and pot groups
  plants/<id>.yaml       one file per plant: status, issues, log
  log.yaml               garden-wide log (the timer, weeding...)
  todo.yaml              one-off jobs (repot the lemon)
  plans/<id>.yaml        season plans: what goes where, and when
  photos/YYYY-MM-DD/     photos referenced from plant logs
  knowledge/crops/       optional: your own crops, or overrides of the built-in ones
  weather/forecast.json  written by the tool
```

```bash
uv run --project ~/path/to/garden-manager garden build ~/path/to/my-garden
```

Start by copying `examples/demo-garden/`. The full file format is in
[docs/data-format.md](docs/data-format.md). How an assistant should log updates
from a photo or a chat message is in [AGENTS.md](AGENTS.md).

## The garden bot (optional)

A Telegram bot of its own: tell it what you did, send photos or a short
walk-around video, or ask `/today 30`. It saves what you send, and a helper
agent (Claude Code, headless, on your own subscription) updates the garden
files and republishes the page. Setup: `uv sync --extra bot`, make a bot with
BotFather, then see `garden_manager/bot/__main__.py` for the settings. The
video plan is in [docs/video-pipeline.md](docs/video-pipeline.md).

## What's built in

- **Crop library** (`garden_manager/knowledge/crops/`): tomato, pepper, basil,
  lettuce, radish, beet, snap pea, marigold, citrus, kumquat, rose, banana,
  plumeria, bougainvillea, pansy, mint. Each has its size, spacing, routine care (how often, in
  which months) and common problems.
- **Region** (`garden_manager/knowledge/regions/`): coastal Southern California
  with monthly climate normals, local quirks and seasonal chores. Add a file for
  your own region.
- **Weather**: a 16-day forecast from [Open-Meteo](https://open-meteo.com/) (free,
  no key), cached in the garden folder. Rain, heat, cold and wind turn into tasks.

## How tasks are worked out

`garden_manager/tasks.py` collects tasks from five places: open issues due for a
check, routine care that's due (going by when each plant's log says it was last
done), the region's seasonal chores, dated steps from season plans, and the
forecast. Plants nobody has looked at in three weeks get a walk-around reminder.

It's designed to forgive neglect. A job that's months overdue is still one task,
so a missed month leaves the list about as long as it was.

## Tests

```bash
uv run pytest
```

## License

MIT
