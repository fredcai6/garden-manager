"""The bot's brain: hand a message to a coding agent working inside the garden folder.

For now the agent is the Claude Code CLI run headless (`claude -p`), on the
owner's own subscription. It reads the garden files, follows the logging steps
in garden-manager's AGENTS.md, edits YAML, commits and publishes, and its final
message becomes the Telegram reply. Swapping in another agent means writing a
different `run_agent`; the bot doesn't care.

Conversation memory: replies continue the same agent session while messages
keep coming (within SESSION_IDLE), then start fresh so the context stays small.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

SESSION_IDLE = dt.timedelta(hours=2)
TIMEOUT_S = 30 * 60  # a long video can wait in the queue before its frames are cut

PROMPT = """You are the helper behind {owner}'s garden bot on Telegram. Your working folder is their garden
(the files described in {manager}/docs/data-format.md). The tool lives in {manager}.

{owner} sent this at {when}:
---
{text}
---
{attachments}
What to do:
- If it reports something seen or done in the garden, log it by following "Logging a garden update" in
  {manager}/AGENTS.md (read it first if you haven't yet in this conversation). Attached photos are in
  inbox/; move the ones worth keeping to photos/YYYY-MM-DD/<plant-id>-N.jpg and reference them.
- For a video or voice note, run this (with a 10 minute Bash timeout; it may wait in the queue):
  `{frames} <file> --out <file without its extension>-frames --names-from .`
  It saves clear frames from the whole walk, sheet-N.jpg (all of them as thumbnails, with frame number and
  time), and prints what was said, if anything, with times. Then, in this order:
  1. Read the plant files and the areas in garden.yaml, so you know every plant and where it stands.
  2. Look at every sheet. The camera moves along a path, so neighbouring frames show neighbouring things. Use
     fixed landmarks (fences, door, windows, bed, pots) and the position notes to work out which plant is
     which; two plants of the same kind are told apart by where they stand, not by colour alone.
     Narration, when there is some, beats looks: words at 14 s are about the frames around 14 s.
  3. For EVERY plant that can be seen, open its best full-size frames: one of the whole plant and any
     close-ups. Close-ups show the most about pests and leaf trouble. Compare with its last log entries and
     open issues.
  4. Log every plant you saw, not only the ones with news, each with one or two photos. Before saving a
     photo under a plant, check that it shows that plant.
  5. In your reply, list any plant in the files that you couldn't find, and any plant in the video that isn't
     in the files. Don't add new plants without asking.
  Never write in the log about the video tool or the transcript, only about the garden.
- If it's a question, answer from the garden files and the crop library.
- If anything changed: run `{garden} check .`, fix problems, commit with a one-line message, then publish
  with `{publish}`.

Your final message is sent to {owner} as a Telegram message in plain text: no markdown at all (no **bold**,
no # headings, no tables). Use short lines and plain numbered lists.
Keep it short and friendly: what you changed, anything worth doing soon, and at most one question.
"""

FRAMES_JOB = "ws run --cores 2 --mem 1500M --expect 3m --name garden-frames --"

DEFAULT_TOOLS = [
    "Read", "Edit", "Write", "Glob", "Grep",
    "Bash(git add:*)", "Bash(git commit:*)", "Bash(git push:*)", "Bash(git status:*)", "Bash(git diff:*)",
    "Bash(git mv:*)", "Bash(ws run:*)", "Bash(scripts/build.sh:*)", "Bash(scripts/publish.sh:*)",
    "Bash(mkdir:*)", "Bash(cp:*)", "Bash(mv:*)", "Bash(ls:*)",
]


@dataclass
class AgentConfig:
    garden_dir: Path
    manager_dir: Path
    owner: str = "the gardener"
    claude: str = "claude"
    model: str = "sonnet"
    publish: str = "scripts/publish.sh"
    extra_tools: list[str] = field(default_factory=list)

    @property
    def garden_cli(self) -> str:
        return str(self.manager_dir / ".venv" / "bin" / "garden")


@dataclass
class AgentResult:
    text: str
    session_id: str | None
    ok: bool


def build_prompt(cfg: AgentConfig, text: str, attachments: list[str], when: dt.datetime) -> str:
    att = ""
    if attachments:
        att = "Attachments (saved in the garden folder):\n" + "\n".join(f"  - {a}" for a in attachments) + "\n"
    publish = f"ws run --cores 1 --mem 1G --expect 3m --name garden-build -- {cfg.publish}"
    return PROMPT.format(
        frames=f"{FRAMES_JOB} {cfg.garden_cli} frames",
        owner=cfg.owner, manager=cfg.manager_dir, garden=cfg.garden_cli, publish=publish,
        when=f"{when:%a %b} {when.day} {when:%H:%M}", text=text.strip() or "(no text)", attachments=att,
    )


def command(cfg: AgentConfig, prompt: str, session_id: str | None) -> list[str]:
    tools = DEFAULT_TOOLS + [f"Bash({cfg.garden_cli}:*)", f"Bash(ws run --cores 1 --mem 1G --expect 3m --name garden-build -- {cfg.publish})"] + cfg.extra_tools
    cmd = [cfg.claude, "-p", prompt, "--output-format", "json", "--model", cfg.model,
           "--permission-mode", "acceptEdits", "--add-dir", str(cfg.manager_dir),
           "--allowedTools", ",".join(tools)]
    if session_id:
        cmd += ["--resume", session_id]
    return cmd


def run_agent(cfg: AgentConfig, prompt: str, session_id: str | None) -> AgentResult:
    try:
        proc = subprocess.run(command(cfg, prompt, session_id), cwd=cfg.garden_dir, capture_output=True,
                              text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return AgentResult("That took too long and I stopped. Some changes may be half done; I'll check next time.", session_id, False)
    try:
        out = json.loads(proc.stdout)
    except json.JSONDecodeError:
        tail = (proc.stderr or proc.stdout or "").strip()[-400:]
        return AgentResult(f"Something went wrong running the helper:\n{tail}", session_id, False)
    ok = not out.get("is_error") and proc.returncode == 0
    return AgentResult(plain(str(out.get("result") or "(no reply)")), out.get("session_id") or session_id, ok)


def plain(text: str) -> str:
    """Telegram shows markdown literally; strip the common bits a model slips in anyway."""
    import re

    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    return text


class Sessions:
    """Remembers one agent session per chat, in a small JSON file."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict = json.loads(path.read_text()) if path.exists() else {}

    def get(self, chat_id: int, now: dt.datetime) -> str | None:
        entry = self.data.get(str(chat_id))
        if not entry:
            return None
        if now - dt.datetime.fromisoformat(entry["last"]) > SESSION_IDLE:
            return None
        return entry["session_id"]

    def put(self, chat_id: int, session_id: str | None, now: dt.datetime) -> None:
        if session_id:
            self.data[str(chat_id)] = {"session_id": session_id, "last": now.isoformat()}
        else:
            self.data.pop(str(chat_id), None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1))

    def reset(self, chat_id: int) -> None:
        self.put(chat_id, None, dt.datetime.now())
