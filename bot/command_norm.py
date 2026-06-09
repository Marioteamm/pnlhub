"""Спільна нормалізація тексту команд (main.py + subscription_gate)."""
import re

ADMIN_PLAIN = re.compile(
    r"^/(listreq|list|admin|addreq|delreq|myid)(@[\w_]+)?(?:\s|$)",
    re.IGNORECASE,
)


def normalize_cmd_text(text: str) -> str:
    if not text:
        return ""
    t = text.strip().lstrip("\ufeff").replace("\u200b", "").replace("\ufeff", "")
    if t.startswith("／"):
        t = "/" + t[1:]
    return t.strip()
