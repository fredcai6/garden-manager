# Walk-around videos: design

**Status (2026-12-30):** stages 1 (frames, `video.py`) and 2 (narration,
`speech.py`) are built and both run from `garden frames`. Stages 3–5 are a
design. Today the bot's helper does them by hand: it reads the narration, looks
at the frames, and logs what it sees.

## The goal

Walk the garden filming and talking ("kumquat's still yellow, lime has that
black stuff again"), send the clip to the garden bot, and get back:

- every plant you passed, with a couple of good photos filed under it
- a status read for each, checked against its history and its crop's known problems
- a short list of proposed log entries and issue updates for you to accept

## Stages

Each stage reads the previous stage's files and writes its own into
`inbox/<date>/<clip>/`, so any stage can be re-run, inspected, or swapped for a
better model without touching the others.

| # | stage | input → output | runs on |
|---|---|---|---|
| 1 | **Frames** (built) | video → `frames/frame-NNNN.jpg`, `frames.json` (time, sharpness), `audio.wav` | CPU (ffmpeg + Pillow) |
| 2 | **Narration** (built) | `audio.wav` → `transcript.json`: about 10 s of speech per entry, with start and end times | local ASR (:8006) |
| 3 | **Who's in view** | frames + transcript + plant roster → `visits.json`: time spans per plant, best frames per plant, crop boxes | vision model |
| 4 | **Diagnosis** | per plant: its best frames, the narration from its span, its recent log and open issues, its crop's `problems:` → `diagnosis/<plant>.json` | vision model |
| 5 | **Proposal** | diagnoses → `proposal.yaml`: log entries, status changes, issue updates, photo moves; summary to Telegram; apply on 👍 | text model + `garden check` |

### 1. Frames (built)

The video is split into equal time slots (at most N), and the sharpest frame of
each is kept, so no stretch of the walk goes missing; near-duplicates are then
skipped. Sharpness is judged on the sharpest patches of the picture, so a
close-up with a blurred background still counts as sharp. `sheet-N.jpg` shows
all of them as labelled thumbnails. Narration is saved as 16 kHz mono
WAV. Re-encoding strips phone metadata (no GPS in the frames).

### 2. Narration (built)

What you say is the cheapest and most reliable label there is: "this is the
kumquat" at 0:14 pins the next few seconds of frames to the kumquat with no
vision at all. Qwen3-ASR on :8006 (the interactive pair) transcribes it. It
gives no timestamps, so the audio is cut into pieces of about 10 s at quiet
moments and each is transcribed on its own. The plant names go along as hints.
Silent pieces are skipped, because the model invents a sentence for them, and so
are pieces where it only reads the hints back (what it does with wind and traffic).

### 3. Who's in view

Give a vision model each kept frame, plus the plant roster: names, where each
plant sits (area, cells, position notes) and one reference photo per plant.
Ask which plants are visible, with a box around each. Then smooth over time,
since a walk-around passes plants in order and a lone frame that disagrees
with its neighbours is probably wrong. Narration mentions override vision when
they conflict.

Full 3D reconstruction of the yard (working out camera positions from the
video) is the heavyweight alternative. It's not worth it at this scale: there
are about 15 plants, each looks different, and the narration already says
where you are.

Later: a small yard map in `garden.yaml` (x/y in feet per area) would let
stage 3 use "the bed is left of the door" as a prior.

### 4. Diagnosis

Per plant, one call with: 3–6 best frames (whole plant plus close crops), the
narration from its time span, the last few log entries and open issues, and
the crop's `problems:` list. It returns structured JSON:

```json
{"plant": "key-lime", "seen": "dusty black film on upper leaves, some curled leaves",
 "matches": [{"problem": "sooty mould from scale", "confidence": "medium"}],
 "status": "watch", "change_since_last": "about the same",
 "want_closer_photo": "stems and leaf undersides"}
```

It must say how sure it is, and ask for a close-up rather than guess. The
diagnosis is a proposal, never written straight into the files.

### 5. Proposal and apply

Turn the diagnoses into concrete edits (append-only log entries, status and
summary changes, issue notes, photo moves to `photos/`), run `garden check`
on a scratch copy, and send a Telegram summary: "Kumquat: about the same,
logged 2 photos · Key lime: black film again, added to the pest issue ·
Apply?" A 👍 applies, commits and publishes.

## Models

| stage | now | later (local) |
|---|---|---|
| 2 narration | Qwen3-ASR on :8006 | same |
| 3, 4 vision | Claude via the bot's helper | a local vision model through the ws broker, once one is set up and benchmarked on our own photos |
| 5 proposal | Claude via the bot's helper | local text model |

Stages run as `ws submit` jobs (frames and ASR are short CPU/GPU jobs), so a
long clip never blocks the bot.

## Telegram limits

The cloud Bot API lets bots download files up to 20 MB, about 15–30 s of phone
video. A local Bot API server lifts that to 2 GB: set `GARDEN_BOT_API`, and
`GARDEN_BOT_API_FETCH` if the server's files aren't directly readable (in
Docker, for example). Call `logOut` once on the cloud API before moving a bot.
