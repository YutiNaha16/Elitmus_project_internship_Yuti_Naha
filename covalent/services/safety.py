"""Scam-pattern nudges and contact-info detection (SF-03, FR-O2).

Deliberately simple, explainable rules. Each rule returns a flag the UI can
explain to the member in plain words. Swap in an ML classifier later.
"""
import re

_PATTERNS = {
    "money": re.compile(
        r"(₹\s?\d|rs\.?\s?\d|\binr\b|\brupees?\b|\bupi\b|\bgpay\b|google ?pay|phone ?pe|paytm|"
        r"send (me )?money|transfer|bank account|loan|\blend\b|\bdeposit\b)", re.I),
    "investment": re.compile(
        r"(crypto|bitcoin|\bbtc\b|usdt|forex|trading (group|app|tips)|double (your |the )?money|"
        r"guaranteed (returns?|profit)|invest(ment)?|stock tips)", re.I),
    "off_platform": re.compile(
        r"(whats ?app|telegram|\bsignal app\b|snap(chat)?|insta(gram)?\b|\bdm me\b|call me on|my number)", re.I),
    "otp": re.compile(r"(\botp\b|one.?time password|verification code|gift ?card|recharge)", re.I),
}

FLAG_TEXT = {
    "money": "This looks like a money request",
    "investment": "This looks like an investment pitch",
    "off_platform": "They want to move off Covalent",
    "otp": "Never share codes or gift cards",
}

_PHONE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_HANDLE = re.compile(r"(?<!\w)@[A-Za-z0-9_.]{3,}")


def scan_message(text: str) -> list[str]:
    flags = [name for name, rx in _PATTERNS.items() if rx.search(text or "")]
    if _PHONE.search(text or ""):
        flags.append("off_platform")
    return sorted(set(flags))


def contains_contact_info(text: str) -> bool:
    t = text or ""
    return bool(_PHONE.search(t) or _EMAIL.search(t) or _HANDLE.search(t) or _PATTERNS["off_platform"].search(t))


def nudge_for(flags: list[str]) -> str | None:
    for key in ("investment", "money", "otp", "off_platform"):
        if key in flags:
            return FLAG_TEXT[key]
    return None
