"""One explicitly requested forecast, held only until dismissed or the session ends."""

import json
from datetime import date
from math import isfinite
from urllib.parse import urlencode

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


def reading(number):
    if type(number) not in (float, int) or not isfinite(number) or abs(number) > 999:
        raise ValueError
    return round(number)


def condition(code):
    for codes, text in [
        ((0, 1), "Clear"),
        ((2,), "Partly cloudy"),
        ((3,), "Overcast"),
        ((45, 48), "Fog"),
        ((51, 53, 55, 56, 57), "Drizzle"),
        ((61, 63, 65, 66, 67, 80, 81, 82), "Rain"),
        ((71, 73, 75, 77, 85, 86), "Snow"),
        ((95, 96, 99), "Thunderstorm"),
    ]:
        if code in codes:
            return text
    return "Conditions unavailable"


def forecast(raw):
    data = json.loads(raw)
    now, day = data["current"], data["daily"]
    temp = reading(now["temperature_2m"])
    humidity = reading(now["relative_humidity_2m"])
    wind = reading(now["wind_speed_10m"])
    if not 0 <= humidity <= 100 or wind < 0:
        raise ValueError
    days = []
    for i in range(5):
        stamp = date.fromisoformat(day["time"][i]).strftime("%a")
        high = reading(day["temperature_2m_max"][i])
        low = reading(day["temperature_2m_min"][i])
        days.append(f"{stamp} {high}°/{low}°")
    return (
        f"{temp}°C  ·  {condition(now['weather_code'])}\n"
        f"Humidity {humidity}%  ·  Wind {wind} km/h\n"
        + "   ".join(days[:3])
        + "\n"
        + "   ".join(days[3:])
        + "\nOpen-Meteo · CC BY 4.0"
    )


class Weather(QObject):
    changed = pyqtSignal(str, bool)

    def __init__(self):
        super().__init__()
        self.network = None
        self.reply = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)

    def clear(self):
        self.timer.stop()
        reply, self.reply = self.reply, None
        if reply:
            reply.abort()
        self.changed.emit("", False)

    def request(self, latitude, longitude):
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError
        self.clear()
        params = urlencode(
            {
                "latitude": f"{latitude:.1f}",
                "longitude": f"{longitude:.1f}",
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min",
                "forecast_days": 5,
                "timezone": "auto",
            }
        )
        request = QNetworkRequest(QUrl("https://api.open-meteo.com/v1/forecast?" + params))
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute,
            QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
        )
        if self.network is None:
            self.network = QNetworkAccessManager(self)
        self.changed.emit("Requesting forecast…", True)
        reply = self.network.get(request)
        self.reply = reply
        reply.setReadBufferSize(65537)
        reply.finished.connect(lambda: self._finish(reply))
        self.timer.start(7000)

    def _timeout(self):
        if self.reply:
            self.reply.abort()

    def _finish(self, reply):
        reply.deleteLater()
        if self.reply is not reply:
            return
        self.timer.stop()
        self.reply = None
        text = "Weather unavailable · Check your connection and retry"
        if (
            reply.error() == QNetworkReply.NetworkError.NoError
            and reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) == 200
            and reply.bytesAvailable() <= 65536
        ):
            try:
                text = forecast(bytes(reply.readAll()))
            except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
                pass
        self.changed.emit(text, False)
