"""Text clean-up for comparing two readings of the same line.

The test tool has its own copy for scoring, so that a change here cannot shift
recorded scores.
"""

import re
import unicodedata

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]")
_HARAKAT = re.compile("[\u064b-\u0652\u0670]")
_ARABIC_FORMS = str.maketrans("ى٠١٢٣٤٥٦٧٨٩", "ي0123456789")


def normalize(text: str, script: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFC", text))
    if script == "arabic":
        text = _HARAKAT.sub("", text).translate(_ARABIC_FORMS)
        text = "".join(c if c.isalnum() else " " for c in text)
    return ("" if script == "japanese" else " ").join(text.split())
