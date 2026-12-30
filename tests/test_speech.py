import array
import math
import wave

from garden_manager import speech


def tone(seconds, level=8000):
    return array.array("h", (int(level * math.sin(i / 5)) for i in range(int(seconds * speech.RATE))))


def test_silence_is_never_sent_and_pieces_keep_their_times(tmp_path, monkeypatch):
    # 9 s of sound, 14 s of silence, 5 s of sound
    samples = tone(9) + array.array("h", [0] * 14 * speech.RATE) + tone(5)
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(speech.RATE)
        w.writeframes(samples.tobytes())
    sent = []
    monkeypatch.setattr(speech, "ask", lambda url, s, names: sent.append(s) or "hello")
    out = speech.transcribe(tmp_path / "a.wav", "http://x")
    assert len(out) == len(sent) == 2  # the all-silent middle piece was skipped
    assert out[0]["t"] == 0.0 and out[1]["t"] < 23 and out[1]["end"] == 28.0


def test_clean_drops_the_language_wrapper():
    assert speech.clean("language English<asr_text>The lime again.</asr_text>") == "The lime again."
    assert speech.clean("plain words") == "plain words"


def test_hints_read_back_are_not_narration():
    names = ["Banana", "Bougainvillea (left of the door)", "Key lime", "Mint"]
    assert speech.echoes_hints("Banana, Bougainvillea (left of the door), Key lime, Mint.", names)
    assert not speech.echoes_hints("The key lime looks better and the mint is fine, banana too.", names)
