import io
import json
from zipfile import ZipFile

import pytest

np = pytest.importorskip("numpy")
sf = pytest.importorskip("soundfile")

from devtools.voice.dataset import analyse, inspect  # noqa: E402


def recording():
    stream = io.BytesIO()
    signal = np.sin(np.arange(64000) * 0.043) * 0.2
    samples = np.pad(signal, 8000)
    sf.write(stream, np.stack([samples, samples], axis=1), 16000, format="WAV")
    return stream.getvalue()


def test_inspection_detects_duplicates_and_never_extracts_paths(tmp_path):
    archive = tmp_path / "test.zip"
    with ZipFile(archive, "w") as f:
        f.writestr("../one.wav", recording())
        f.writestr("two.wav", recording())
        f.writestr("two.txt", "test")
        f.writestr("bad.wav", b"invalid")
    info = inspect(archive, tmp_path / "out")
    assert info["errors"] == ["bad.wav"]
    assert info["audio"] == 2 and info["duplicates"] == 1 and info["text_files"] == 1
    assert not (tmp_path / "one.wav").exists()
    rows = json.loads((tmp_path / "out/inspection.json").read_text())["files"]
    assert rows[1]["source_text"] == "test"
    assert not rows[0]["source_text"]


def test_normalises_and_flags_effect_names():
    info, samples = analyse(recording(), "ringtone.wav")
    assert info["channels"] == 2 and samples.ndim == 1
    assert info["duration"] == 5 and 4 < info["trimmed"] < 4.2
    assert np.sqrt(np.mean(samples**2)) == pytest.approx(0.1, abs=0.001)
    assert not info["candidate"]


def test_review_requires_independent_confirmation_and_never_enrols(tmp_path, monkeypatch):
    from devtools.voice import prepare

    archive = tmp_path / "voice.zip"
    report = tmp_path / "scan"
    with ZipFile(archive, "w") as source:
        source.writestr("../sample.wav", recording())
    inspect(archive, report)
    path = report / "inspection.json"
    info = json.loads(path.read_text())
    info["files"][0]["asr_draft"] = "One."
    path.write_text(json.dumps(info))
    monkeypatch.setattr(prepare, "embed", lambda *_: np.ones(3))
    monkeypatch.setattr(prepare, "decode", lambda *_: "Two.")
    review = tmp_path / "review"
    assert prepare.prepare(archive, path, review, None, None) == (1, 0)
    target = review / info["files"][0]["digest"]
    sound = sf.info(target / "reference.wav")
    assert sound.channels == 1 and sound.samplerate == 24000
    assert (target / "speaker.npy").exists()
    assert not (target / "agreed-draft.txt").exists()
    assert not (target / "reference.txt").exists()
