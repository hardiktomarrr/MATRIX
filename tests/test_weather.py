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
