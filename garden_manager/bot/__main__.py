"""Run the garden bot: python -m garden_manager.bot

Settings come from the environment (put them in an env file for systemd):

  GARDEN_BOT_TOKEN    the bot's token from BotFather (required)
  GARDEN_BOT_CHATS    comma-separated Telegram chat ids allowed to use it (required;
                      message the bot once and it tells you yours)
  GARDEN_DIR          the garden folder (default: current directory)
  GARDEN_MANAGER_DIR  the garden-manager checkout (default: the one this code runs from)
  GARDEN_OWNER        what to call the gardener in prompts (default "the gardener")
  GARDEN_SITE_URL     link to the published status page (optional)
  GARDEN_AGENT_MODEL  model for the helper (default "sonnet")
  GARDEN_PUBLISH      publish command, relative to the garden (default scripts/publish.sh)
  GARDEN_BOT_API      local Bot API server base, e.g. http://localhost:8081/bot (optional)
  GARDEN_BOT_API_FETCH  how to copy a file off that server, with {src} and {dest}; for one in
                      Docker: docker cp CONTAINER:{src} {dest} (default: cp {src} {dest})
  GARDEN_ASR_URL      speech recognition for narration, e.g. http://localhost:8006/v1 (optional)
  GARDEN_BOT_STATE    where session memory lives (default ~/.local/state/garden-bot)
"""

import logging
import os
import sys
from pathlib import Path

from .agent import AgentConfig
from .telegram_bot import BotConfig, build


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs every poll, token included
    token = os.environ.get("GARDEN_BOT_TOKEN")
    chats = {int(c) for c in os.environ.get("GARDEN_BOT_CHATS", "").replace(" ", "").split(",") if c}
    if not token:
        print("GARDEN_BOT_TOKEN is not set", file=sys.stderr)
        return 2
    if not chats:
        logging.warning("GARDEN_BOT_CHATS is empty: the bot will only tell people their chat id")
    agent = AgentConfig(
        garden_dir=Path(os.environ.get("GARDEN_DIR", ".")).resolve(),
        manager_dir=Path(os.environ.get("GARDEN_MANAGER_DIR", Path(__file__).resolve().parents[2])),
        owner=os.environ.get("GARDEN_OWNER", "the gardener"),
        model=os.environ.get("GARDEN_AGENT_MODEL", "sonnet"),
        publish=os.environ.get("GARDEN_PUBLISH", "scripts/publish.sh"),
    )
    cfg = BotConfig(
        token=token,
        chats=chats,
        agent=agent,
        state_dir=Path(os.environ.get("GARDEN_BOT_STATE", Path.home() / ".local/state/garden-bot")),
        site_url=os.environ.get("GARDEN_SITE_URL", ""),
        api_url=os.environ.get("GARDEN_BOT_API", ""),
        api_fetch=os.environ.get("GARDEN_BOT_API_FETCH") or BotConfig.api_fetch,
    )
    build(cfg).run_polling(allowed_updates=["message"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
