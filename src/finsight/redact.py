"""Replace private details in a user's question with placeholders (D57).

Patterns only: they catch things with a fixed shape. Names and companies ("I'm Jane from Contoso") get through.
"""

import re

_PATTERNS = {
    "[EMAIL]": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    # Strict on purpose: filing questions are full of numbers, so a phone number needs a + or the US 3-3-4 shape.
    "[PHONE]": re.compile(
        r"(?<!\w)\+\d[\d ().-]{6,16}\d(?!\w)"
        r"|(?<![\w$.,-])(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w,-])"
    ),
}


def redact(text: str) -> str:
    for placeholder, pattern in _PATTERNS.items():
        text = pattern.sub(placeholder, text)
    return text
