"""Auto-redaction of secrets and personal data BEFORE anything is written to disk.

Best-effort pattern matching. It will not catch everything; treat it as a safety
net, not a guarantee.
"""
import re

_PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("GITHUB_TOKEN", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b")),
    ("API_KEY", re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}|xox[baprs]-[A-Za-z0-9\-]{10,})\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")),
    ("BEARER", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}")),
    ("PASSWORD", re.compile(r"(?i)\b(pass(?:word|wd)?|pwd|secret|token|api[_-]?key)\b(\s*[:=]\s*|\s+is\s+)(\S+)")),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("PHONE", re.compile(r"(?<![\w.])\+?\d[\d\s\-().]{8,17}\d(?![\w])")),
]


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def redact(text: str):
    """Return (clean_text, counts) where counts maps label -> number redacted."""
    counts = {}

    def bump(label):
        counts[label] = counts.get(label, 0) + 1

    for label, pat in _PATTERNS:
        if label == "PASSWORD":
            def sub(m, label=label):
                bump(label)
                return f"{m.group(1)}{m.group(2)}[REDACTED:{label}]"
            text = pat.sub(sub, text)
        elif label == "CARD":
            def sub(m, label=label):
                digits = re.sub(r"\D", "", m.group(0))
                if 13 <= len(digits) <= 19 and _luhn(digits):
                    bump(label)
                    return f"[REDACTED:{label}]"
                return m.group(0)
            text = pat.sub(sub, text)
        elif label == "PHONE":
            def sub(m, label=label):
                digits = re.sub(r"\D", "", m.group(0))
                # require 10-13 digits so years/ids/short numbers are left alone
                if 10 <= len(digits) <= 13:
                    bump(label)
                    return f"[REDACTED:{label}]"
                return m.group(0)
            text = pat.sub(sub, text)
        else:
            def sub(m, label=label):
                bump(label)
                return f"[REDACTED:{label}]"
            text = pat.sub(sub, text)
    return text, counts
