"""Turn a spoken or typed bus request into a redBus route page.

MATRIX only opens the page. It does not read fares, book or pay.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from matrix.tools.contracts import ToolError

REDBUS_HOME = "https://www.redbus.in/"
REDBUS_ROUTE = "https://www.redbus.com/bus-ticket/{}-to-{}"

MONTHS = (
    "january february march april may june july august september october november december"
).split()
_ORDINALS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth"
).split()
_CARDINALS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()

# Local speech recognition may spell out the day of the month.
DAY_WORDS = {word: n for words in (_ORDINALS, _CARDINALS) for n, word in enumerate(words, 1)}
for _n, _word in enumerate(_ORDINALS[:9], 1):
    DAY_WORDS[f"twenty {_word}"] = DAY_WORDS[f"twenty {_CARDINALS[_n - 1]}"] = 20 + _n
DAY_WORDS |= {"thirtieth": 30, "thirty": 30, "thirty first": 31, "thirty one": 31}

_DAY = (
    r"(?:\d{1,2}(?:st|nd|rd|th)?|"
    + "|".join(sorted(DAY_WORDS, key=len, reverse=True)).replace(" ", "[ -]")
    + ")"
)
_MONTH = rf"(?:{'|'.join(MONTHS)}|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"
_DATE = (
    r"(?:day after tomorrow|today|tonight|tomorrow|"
    rf"(?:the )?{_DAY}(?: of)? {_MONTH}(?:,? \d{{4}})?|"
    rf"{_MONTH} (?:the )?{_DAY}(?:,? \d{{4}})?)"
)
DATE_TAIL = re.compile(rf"(.+?),?(?: on| for)? ({_DATE})", re.I)

BUS_SEARCH = re.compile(
    r"(?:(?:i (?:want|need) (?:to (?:find|see|book) )?)|"
    r"(?:(?:open red ?bus(?:\.in)?,? (?:and |and then |then ))?"
    r"(?:find|search(?: for)?|show|check|get|look up|book)(?: me)? ))?"
    r"(?:(?:a|the|some|all|available) )?"
    r"bus(?:es)?(?: tickets?)? from (.+?) to (.+)",
    re.I,
)
REDBUS_OPEN = re.compile(
    r"(?:open|visit|launch|start|go to) (?:www\.)?red ?bus(?:\.in| dot in)?", re.I
)

PLACE = re.compile(r"[^\W\d_][^\W\d_ .'-]*(?:[ .'-]+[^\W\d_]+)*\.?")
# If one of these is left in a city name, part of the request was not understood.
NOT_A_PLACE = frozenset(
    "today tonight tomorrow morning afternoon evening night next this weekend week on for "
    "at under below above after before with by and monday tuesday wednesday thursday friday "
    "saturday sunday sleeper seater ac".split()
) | frozenset(MONTHS)

HELP = "I couldn't read that route or date. Try “Find buses from Delhi to Jaipur on 5 January”."


def parse_bus(text):
    match = BUS_SEARCH.fullmatch(text)
    if not match:
        return None
    origin = match[1]
    destination = re.sub(r" (?:on|in|from) red ?bus(?:\.in)?\b", "", match[2], flags=re.I)
    when = "any"
    if dated := DATE_TAIL.fullmatch(destination):
        destination, when = dated[1], dated[2]
    return {"origin": origin.strip(), "destination": destination.strip(), "when": when.strip()}


def travel_date(text, today):
    words = " ".join(text.casefold().replace(",", " ").split())
    if words == "any":
        return None
    relative = {"today": 0, "tonight": 0, "tomorrow": 1, "day after tomorrow": 2}
    if words in relative:
        return today + timedelta(days=relative[words])
    words = re.sub(r"\b(?:the|of) ", "", words)
    year = None
    if match := re.fullmatch(r"(.+) (\d{4})", words):
        words, year = match[1], int(match[2])
    parts = words.split()
    named = [i for i, word in enumerate(parts) if re.fullmatch(_MONTH, word)]
    if len(named) != 1:
        raise ToolError(HELP)
    month = next(n for n, name in enumerate(MONTHS, 1) if name.startswith(parts[named[0]][:3]))
    day_text = " ".join(parts[: named[0]] + parts[named[0] + 1 :]).replace("-", " ")
    numeric = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", day_text)
    day = int(numeric[1]) if numeric else DAY_WORDS.get(day_text)
    if day is None:
        raise ToolError(HELP)
    # Without a year, use the next time this day comes round.
    for candidate in (year,) if year else (today.year, today.year + 1):
        try:
            when = date(candidate, month, day)
        except ValueError:
            continue
        if when >= today:
            return when
    raise ToolError("That travel date is invalid or has passed.")


@dataclass(frozen=True, slots=True)
class Trip:
    origin: str
    destination: str
    when: date | None

    @property
    def url(self):
        slugs = (
            "-".join(re.sub(r"[.']", "", city).casefold().replace("-", " ").split())
            for city in (self.origin, self.destination)
        )
        return REDBUS_ROUTE.format(*slugs)

    @property
    def day(self):
        return f"{self.when.day} {self.when:%B %Y}" if self.when else ""

    @property
    def label(self):
        when = f"{self.when:%a}, {self.day}" if self.when else "no date given"
        return f"{self.origin} to {self.destination} · {when}"

    @property
    def request(self):
        """The same search as a command, so that the user can correct it."""
        return f"{self.origin} to {self.destination}" + (f" on {self.day}" if self.day else "")


def bus_trip(origin, destination, when, *, today=None):
    cities = []
    for city in (origin, destination):
        words = city.casefold().replace("-", " ").split()
        if len(city) > 40 or not PLACE.fullmatch(city) or NOT_A_PLACE.intersection(words):
            raise ToolError(HELP)
        cities.append(" ".join(word.capitalize() for word in city.rstrip(".").split()))
    if cities[0].casefold() == cities[1].casefold():
        raise ToolError("The starting city and destination are the same.")
    return Trip(*cities, travel_date(when, today or date.today()))
