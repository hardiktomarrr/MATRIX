from dataclasses import replace

import pytest

from matrix.config import InvalidPreferences
from matrix.core.appearance import Appearance, Mode
from matrix.platform import metrics
from matrix.ui.desktop import DesktopWorker


def test_independent_monitor_round_trip(tmp_path):
    path = tmp_path / "primary-ui.json"
    prefs = Appearance.load(path)
    assert prefs.mode == Mode.ORB
    prefs = replace(prefs, mode=Mode.FULL, high_contrast=True, scale=115)
    prefs = prefs.moved("a" * 16, 20, 30).moved("b" * 16, 0, 45)
    prefs.save(path)
    assert Appearance.load(path) == prefs
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "raw",
    [
        '{"mode":"bad"}',
        '{"hotkey":"run"}',
        '{"api_key":null}',
        '{"scale":true}',
        '{"positions":{"1234567890abcdef":[1,-1]}}',
    ],
)
def test_appearance_validation(tmp_path, raw):
    path = tmp_path / "primary-ui.json"
    path.write_text(raw)
    with pytest.raises(InvalidPreferences):
        Appearance.load(path)


def test_pending_preference_flush(qtbot, tmp_path):
    worker = DesktopWorker(tmp_path / "ui.json")
    with qtbot.waitSignal(worker.loaded):
        worker.thread.start()
    try:
        for i in range(75):
            worker.save(Appearance().moved("a" * 16, i, i))
    finally:
        worker.stop()
        worker.thread.join(2)
    assert Appearance.load(worker.path).positions["a" * 16] == [74, 74]


def test_degraded_metrics(monkeypatch):
    def missing(*args, **kwargs):
        raise OSError

    for name in ("cpu_percent", "virtual_memory", "net_if_stats", "sensors_battery"):
        monkeypatch.setattr(metrics.psutil, name, missing)
    monkeypatch.setattr(metrics, "volume", missing)
    assert metrics.sample() == metrics.Metrics()


def test_desktop_names_only(tmp_path):
    (tmp_path / "firefox.desktop").write_text("[Desktop Entry]\nName=Web\nType=Application\n")
    assert metrics.installed_apps(tmp_path) == {"browser": "Web"}
