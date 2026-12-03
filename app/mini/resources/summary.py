"""Contact scrubbing shared by summary, title and tags.

The list endpoint must not expose any contact detail. We deliberately use a
conservative mask: anything that looks like a phone number (with or without
separators), a QQ/WeChat id, an e-mail address or a long digit run is replaced
with a fixed marker before the 60-character summary is taken.
"""

from __future__ import annotations

import re

MAX_SUMMARY_CHARS = 60
MASK = "[已隐藏]"

_PATTERNS = (
    # Mainland mobile, optional +86, separators allowed: 138-0013-8000.
    re.compile(r"(?<!\d)(?:\+?86[-\s._]?)?1[3-9](?:[-\s._]?\d){9}(?!\d)"),
    # Landline with area code.
    re.compile(r"(?<!\d)0\d{2,3}[-\s._]?\d{7,8}(?!\d)"),
    # E-mail.
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # WeChat / QQ handles.
    re.compile(r"(?:微信|wechat|wx|vx|v信)\s*[:：]?\s*[A-Za-z][-_A-Za-z0-9]{5,19}", re.I),
    re.compile(r"[Vv]\s*[:：]\s*[A-Za-z][-_A-Za-z0-9]{5,19}"),
    re.compile(r"(?:QQ|扣扣)\s*[:：]?\s*\d(?:[-\s._]?\d){4,11}", re.I),
    # Bare long digit runs (QQ numbers, unformatted phones, account ids).
    re.compile(r"(?<!\d)\d{5,}(?!\d)"),
)


def scrub_contacts(text: str) -> str:
    value = text or ""
    for pattern in _PATTERNS:
        value = pattern.sub(MASK, value)
    return value


def build_summary(description: str) -> str:
    return scrub_contacts(description)[:MAX_SUMMARY_CHARS]
