import json

import pytest

from matrix.ui.weather import forecast


def test_weather_response_validation():
    data = {
        "current": {
            "temperature_2m": 14,
            "relative_humidity_2m": 78,
            "wind_speed_10m": 7,
            "weather_code": 3,
        },
        "daily": {
            "time": [f"2026-12-0{i}" for i in range(1, 6)],
            "temperature_2m_max": [18] * 5,
            "temperature_2m_min": [8] * 5,
        },
    }
    text = forecast(json.dumps(data))
    assert "14°C" in text and "Overcast" in text and text.count("18°/8°") == 5
    data["current"]["temperature_2m"] = None
    with pytest.raises(ValueError):
        forecast(json.dumps(data))


def test_weather_is_bounded_and_revocable(qapp):
    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtNetwork import QNetworkRequest

    from matrix.ui.weather import Weather

    class Reply(QObject):
        finished = pyqtSignal()
        aborted = False

        def setReadBufferSize(self, size):
            self.size = size

        def abort(self):
            self.aborted = True
            self.finished.emit()

    class Transport:
        def get(self, request):
            self.request = request
            self.reply = Reply()
            return self.reply

    client = Weather()
    events = []
    client.changed.connect(lambda text, active: events.append((text, active)))
    transport = Transport()
    client.network = transport
    client.request(14.55, 30.05)
    assert events[-1][1]
    url = transport.request.url()
    assert url.scheme() == "https" and url.host() == "api.open-meteo.com"
    assert "latitude=14.6" in url.query()
    assert transport.request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute) == (
        QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
    )
    assert client.timer.isActive() and client.timer.interval() == 7000
    client.clear()
    assert not client.timer.isActive() and client.reply is None
    assert transport.reply.aborted and events[-1] == ("", False)
    assert transport.reply.size == 65537
