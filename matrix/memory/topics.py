"""Small, deterministic topic matching for local context and recall."""

import re
import unicodedata

STOP_WORDS = set(
    "a about all am an and are as at be can could did do does for from give had has have "
    "how i in is it its me more my of on or please say show tell that the their them then "
    "there these they this those to use was we were what when where which who why will "
    "with would you your example remember know explain question".split()
)


def key(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


def terms(text):
    return frozenset(key(text).split()) - STOP_WORDS
