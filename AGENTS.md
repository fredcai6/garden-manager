# garden-manager: notes for agents

This repo is the **tool**. A person's garden lives in a separate folder (often a
private repo) that the tool reads. The demo garden in `examples/demo-garden/` is
made up. Use it for tests and the public demo, and never put real data in it.

## Layout

| path | what |
|---|---|
| `garden_manager/model.py` | loads and validates a garden folder |
| `garden_manager/tasks.py` | works out tasks (issues, care, chores, plans, weather) and time-budget sessions |
| `garden_manager/weather.py` | Open-Meteo forecast, cached in `<garden>/weather/forecast.json` |
| `garden_manager/site.py` + `templates/` + `static/` | the static website |
| `garden_manager/faces.py` | the little plant characters whose faces show each plant's status |
| `garden_manager/cli.py` | `garden check / build / today / weather / keys / frames` |
| `garden_manager/video.py` | stage 1 of the video pipeline: sharp, distinct frames + audio from a clip |
| `garden_manager/speech.py` | stage 2: timed narration from the audio, via a local speech recogniser (`GARDEN_ASR_URL`) |
| `garden_manager/bot/` | the Telegram garden bot: instant commands, everything else handed to a helper agent (`claude -p`) |
| `docs/video-pipeline.md` | the walk-around video design (stages 1–2 built, 3–5 designed) |
| `garden_manager/knowledge/` | crop library and regions (YAML) |
| `docs/data-format.md` | **the file format: read this before editing any garden** |
| `scripts/screenshot.sh` | screenshots of a built site for a visual check |
| `scripts/publish-demo.sh` | rebuilds the demo garden onto GitHub Pages (demo only, never a real garden) |

## Checks

```bash
uv sync
uv run pytest
uv run garden check examples/demo-garden
uv run garden build examples/demo-garden --out site/demo --offline
scripts/screenshot.sh site/demo /tmp/shots      # then look at the PNGs
```

On Tommy's workstation, run builds and screenshots through the `ws` queue
(`ws run --cores 1 --mem 1G --expect 2m --name garden-build -- ...`). pytest
queues itself.

## Logging a garden update (from a chat message or photos)

This is the main job. Keep it small and faithful to what the person said.

0. **Not about one plant?** (the timer, weeding, buying soil) Append to
   `<garden>/log.yaml` instead, and add a one-off job to `todo.yaml` if
   something needs doing later.
1. **Find the plant file** in `<garden>/plants/`. If the plant is new, copy a
   similar file and change `id` (equal to the file name), `name`, `crop`, `area`,
   `cells`, `status`. If its crop is not in the library, add
   `<garden>/knowledge/crops/<crop>.yaml` (copy a built-in one).
2. **Save photos** to `<garden>/photos/YYYY-MM-DD/<plant-id>-N.jpg`.
3. **Append a log entry** at the end of `log:`, dated the day it happened. Put
   what was seen or done in plain words. Never edit or delete old entries.
4. **Mark work done**: if the person did a task, add its key to `did:`
   (`garden today <garden>` prints keys; `garden keys <garden>` lists care and chore keys).
5. **Update the plant's present state**: `status` and `summary` describe *now*.
   Rewrite the summary in one or two sentences.
6. **Issues**: open one for a new problem (with `suspects`, `actions` and a
   `next_check` one to three weeks out). On a follow-up, add to its notes, move
   `next_check`, or set `status: resolved` with `closed:`.
7. **Run `garden check <garden>`** and fix anything it reports. Then build.
8. **Tell the person** in a line or two what changed, and anything that looks
   worth doing.

Reading a photo: describe what is visible (leaf colour and pattern, which leaves:
old or new, spots, pests, wilting, fruit). Say how sure you are. Check the crop's
`problems:` list for matching signs. Don't claim a diagnosis the photo can't
support. Open an issue with suspects and a next check instead.

## The garden bot

Its own Telegram bot (not the journal bot), run with `python -m garden_manager.bot`;
settings are listed at the top of `garden_manager/bot/__main__.py`. `/today`,
`/status` and `/new` answer straight from the files. Other messages are saved
to `<garden>/inbox/` and handed to the helper: Claude Code headless, run
inside the garden folder, with a short list of allowed tools. Its final
message is the reply. The prompt is `PROMPT` in `bot/agent.py`. When you are
that helper, follow "Logging a garden update" above.

Install with `uv sync --extra bot` (adds python-telegram-bot and a bundled ffmpeg).

## Changing the tool

- Keep the site static: no JavaScript, no outside requests. It is served behind
  a strict Content-Security-Policy.
- Tasks must forgive neglect: an overdue job is one task, not many.
- New fields go in `docs/data-format.md` and the demo garden in the same change,
  with a test in `tests/`.
- Wording on the site is plain and friendly. No jargon.
