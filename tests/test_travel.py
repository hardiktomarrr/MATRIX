from datetime import date

import pytest

from matrix.tools.contracts import ToolError
from matrix.tools.intent import parse
from matrix.tools.travel import bus_trip

TODAY = date(2026, 12, 30)


@pytest.mark.parametrize(
    ("text", "origin", "destination", "when"),
    [
        ("Find buses from Delhi to Jaipur.", "Delhi", "Jaipur", None),
        ("Could you show me buses from Pune to Mumbai today?", "Pune", "Mumbai", TODAY),
        (
            "Book a bus ticket from Delhi to Jaipur on 5 January",
            "Delhi",
            "Jaipur",
            date(2027, 1, 5),
        ),
        (
            "SEARCH FOR BUSES FROM NEW DELHI TO AGRA ON FIFTH JANUARY",
            "New Delhi",
            "Agra",
            date(2027, 1, 5),
        ),
        (
            "Open redbus and find buses from Delhi to Manali January 21st, 2027",
            "Delhi",
            "Manali",
            date(2027, 1, 21),
        ),
        (
            "Buses from Delhi to Jaipur on redBus day after tomorrow",
            "Delhi",
            "Jaipur",
            date(2027, 1, 1),
        ),
        (
            "I want to book a bus from Delhi to Jaipur for the twenty first of March",
            "Delhi",
            "Jaipur",
            date(2027, 3, 21),
        ),
        ("Check buses from Delhi to Jaipur on 31 December", "Delhi", "Jaipur", date(2026, 12, 31)),
    ],
)
def test_bus_request(text, origin, destination, when):
    name, values = parse(text)
    assert name == "browser.bus_search"
    trip = bus_trip(**values, today=TODAY)
    assert (trip.origin, trip.destination, trip.when) == (origin, destination, when)


def test_edited_request_means_the_same_trip():
    trip = bus_trip("delhi", "jaipur", "5 jan", today=TODAY)
    assert bus_trip(**parse("Find buses from " + trip.request)[1], today=TODAY) == trip
    assert trip.url == "https://www.redbus.com/bus-ticket/delhi-to-jaipur"


@pytest.mark.parametrize(
    "tail",
    [
        "next Friday",
        "on 5/1",
        "on the fifth",
        "tomorrow morning",
        "under 500",
        "on 31 February",
        "on 5 January 2020",
    ],
)
def test_unclear_details_are_refused_rather_than_guessed(tail):
    _, values = parse(f"Find buses from Delhi to Jaipur {tail}")
    with pytest.raises(ToolError):
        bus_trip(**values, today=TODAY)


def test_same_city_and_addresses_are_refused():
    for destination in ("Delhi", "jaipur/../../x", "jaipur?a=1"):
        with pytest.raises(ToolError):
            bus_trip("Delhi", destination, "any", today=TODAY)


def test_other_requests_are_left_alone():
    assert parse("Open redBus") == parse("open red bus") == ("browser.redbus", {})
    assert parse("How do I find buses from Delhi to Jaipur?") is None
    assert parse("Tell me about buses from the nineties") is None
    assert parse("Are there buses from Delhi to Jaipur?") is None
