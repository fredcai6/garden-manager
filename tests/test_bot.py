"""The bot's pieces that don't need Telegram or a model."""

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from garden_manager.bot.agent import AgentConfig, Sessions, build_prompt, command, run_agent

DEMO = Path(__file__).parent.parent / "examples" / "demo-garden"
MANAGER = Path(__file__).parent.parent


def cfg():
    return AgentConfig(garden_dir=DEMO, manager_dir=MANAGER, owner="Sam", claude="fake-claude")


def test_prompt_carries_message_attachments_and_procedure():
    p = build_prompt(cfg(), "watered the lemon", ["inbox/2027-05-15/101500-photo-1.jpg"], dt.datetime(2027, 5, 15, 10, 15))
    assert "watered the lemon" in p and "101500-photo-1.jpg" in p
    assert "Logging a garden update" in p and "Sam" in p
    assert "ws run" in p  # publishing goes through the queue


def test_command_resumes_session_and_limits_tools():
    cmd = command(cfg(), "hi", "abc-123")
    assert cmd[:2] == ["fake-claude", "-p"]
    assert cmd[cmd.index("--resume") + 1] == "abc-123"
    tools = cmd[cmd.index("--allowedTools") + 1]
    assert "Edit" in tools and "Bash(git commit:*)" in tools
    assert "Bash(rm" not in tools


def test_run_agent_parses_json(monkeypatch):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "Logged it 🌱", "session_id": "s1"}), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    r = run_agent(cfg(), "prompt", None)
    assert r.ok and r.text == "Logged it 🌱" and r.session_id == "s1"


def test_run_agent_reports_garbage(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "boom"))
    r = run_agent(cfg(), "prompt", "s1")
    assert not r.ok and "boom" in r.text


def test_sessions_expire_after_idle(tmp_path):
    s = Sessions(tmp_path / "s.json")
    t0 = dt.datetime(2027, 5, 15, 9, 0)
    s.put(42, "sess", t0)
    assert Sessions(tmp_path / "s.json").get(42, t0 + dt.timedelta(minutes=30)) == "sess"
    assert s.get(42, t0 + dt.timedelta(hours=3)) is None
    s.reset(42)
    assert s.get(42, t0) is None


def test_status_text_lists_worried_plants():
    pytest.importorskip("telegram")
    from garden_manager.bot.telegram_bot import chunks, status_text

    text = status_text(DEMO, "https://example.org/garden/")
    assert "Shishito" in text and "Early Girl" in text and "https://example.org/garden/" in text
    assert all(len(c) <= 4000 for c in chunks("x\n" * 5000))


def test_frames_from_a_synthetic_video(tmp_path):
    ffmpeg_mod = pytest.importorskip("imageio_ffmpeg")
    from garden_manager.video import extract_frames

    video = tmp_path / "walk.mp4"
    # 6 seconds: 3 s of a static test card, then 3 s of a moving pattern
    subprocess.run([ffmpeg_mod.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=3",
                    "-f", "lavfi", "-i", "mandelbrot=size=320x240:rate=10", "-filter_complex",
                    "[1]trim=duration=3,setpts=PTS-STARTPTS[b];[0][b]concat=n=2:v=1", "-pix_fmt", "yuv420p", str(video)], check=True)
    out = extract_frames(video, tmp_path / "frames", every_s=0.5, max_frames=5)
    assert 1 <= len(out["frames"]) <= 5
    assert (tmp_path / "frames" / "frames.json").exists()
    assert not (tmp_path / "frames" / "_raw").exists()
    assert out["audio"] is None


def test_plain_strips_markdown():
    from garden_manager.bot.agent import plain

    assert plain("**This week:**\n## Later\n1. water") == "This week:\nLater\n1. water"


def test_fetch_local_copies_the_servers_own_path(tmp_path):
    pytest.importorskip("telegram")
    from garden_manager.bot.telegram_bot import BotConfig, fetch_local

    src = tmp_path / "on server.mp4"
    src.write_bytes(b"clip")
    c = BotConfig(token="1:x", chats=set(), agent=cfg(), state_dir=tmp_path, api_url="http://localhost:8081/bot")
    # python-telegram-bot prefixes paths it can't see on this machine with the file URL
    fetch_local(c, f"http://localhost:8081/file/bot1:x/{src}", tmp_path / "got.mp4")
    assert (tmp_path / "got.mp4").read_bytes() == b"clip"


def test_closeup_with_blurred_background_beats_an_evenly_soft_view():
    pytest.importorskip("PIL")
    from PIL import Image, ImageFilter

    from garden_manager.video import sharpness

    noise = Image.effect_noise((640, 640), 80)
    soft = noise.filter(ImageFilter.GaussianBlur(1.5))
    closeup = noise.filter(ImageFilter.GaussianBlur(8))
    closeup.paste(noise.crop((200, 200, 440, 440)), (200, 200))
    assert sharpness(closeup) > sharpness(soft)
