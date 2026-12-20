from dataclasses import asdict
from stat import S_IMODE

import pytest

from matrix.config import (
    InvalidPreferences,
    Preferences,
    load_preferences,
    profile_path,
    save_preferences,
)


def test_defaults_and_private_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = profile_path()
    assert not any(asdict(load_preferences(path)).values())
    assert not path.exists()
    prefs = Preferences(microphone=True)
    save_preferences(path, prefs)
    assert load_preferences(path) == prefs
    assert S_IMODE(path.stat().st_mode) == 0o600
    assert S_IMODE(path.parent.stat().st_mode) == 0o700
    save_preferences(path, Preferences())
    assert load_preferences(path) == Preferences()


@pytest.mark.parametrize(
    "raw",
    [
        '{"api_key":null}',
        '{"cloud":"yes"}',
        '{"camera":1}',
        "[]",
        "{",
        " " * 4096 + "{}",
        "[" * 2000,
    ],
)
def test_reject_untrusted_configuration(tmp_path, raw):
    path = tmp_path / "primary.json"
    path.write_text(raw)
    with pytest.raises(InvalidPreferences):
        load_preferences(path)
    assert path.read_text() == raw
