"""List-item projection: 60-character summary with contact masking.

The resource description may contain contact details written by the publisher.
The list endpoint never returns the full description, and the 60-character
summary is additionally scrubbed so that phone / e-mail / WeChat identifiers do
not leak through the excerpt.
"""

from __future__ import annotations

import re

MAX_SUMMARY_CHARS = 60
MASK = "[已隐藏]"

_PATTERNS = (
    re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),                       # mainland mobile
    re.compile(r"(?<!\d)0\d{2,3}-?\d{7,8}(?!\d)"),                  # landline
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),  # e-mail
    re.compile(r"(?:微信|wechat|wx)\s*[:：]?\s*[A-Za-z][-_A-Za-z0-9]{5,19}", re.I),
)


def build_summary(description: str) -> str:
    text = description or ""
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return text[:MAX_SUMMARY_CHARS]
