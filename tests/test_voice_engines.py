import io
import tarfile

import pytest

from matrix.audio.engines import read_prompt
from matrix.audio.install import extract, provision


def test_installer_checks_model_before_publish(tmp_path):
    archive = tmp_path / "download"
    archive.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Checksum"):
        provision("piper", tmp_path / "root", archive)
    assert not list((tmp_path / "root").iterdir())


def test_extract_only_normal_files_below_expected_folder(tmp_path):
    archive = tmp_path / "download"
    with tarfile.open(archive, "w:bz2") as file:
        for name in ("allowed/weights", "other", "allowed/../escape", "allowed/test.py"):
            item = tarfile.TarInfo(name)
            item.size = 3
            file.addfile(item, io.BytesIO(b"abc"))
        link = tarfile.TarInfo("allowed/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/"
        file.addfile(link)
    extract(archive, tmp_path / "root", "allowed")
    assert [p.name for p in (tmp_path / "root").rglob("*")] == ["allowed", "weights"]


def test_reference_is_short_validated_mono(tmp_path):
    np = pytest.importorskip("numpy")
    sf = pytest.importorskip("soundfile")
    (tmp_path / "reference.txt").write_text("test")
    wav = tmp_path / "reference.wav"
    sf.write(wav, np.zeros(32000), 16000)
    with pytest.raises(ValueError):
        read_prompt(tmp_path)
    sf.write(wav, np.sin(np.arange(32000)), 16000)
    text, pcm, rate = read_prompt(tmp_path)
    assert text == "test" and len(pcm) == 2 * rate
