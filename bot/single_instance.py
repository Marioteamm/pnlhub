"""Запобігання подвійному запуску бота з одним BOT_TOKEN."""

from __future__ import annotations

import atexit
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

_PID_FILE = Path(__file__).resolve().parents[1] / "data" / "bot.pid"


def acquire_instance_lock() -> None:
    """Створює PID-lock; виходить якщо інший процес уже працює."""
    _PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()

    if _PID_FILE.exists():
        try:
            old_pid = int(_PID_FILE.read_text(encoding="utf-8").strip())
        except ValueError:
            old_pid = None

        if old_pid and _process_alive(old_pid) and old_pid != pid:
            raise RuntimeError(
                f"Бот уже запущений (PID {old_pid}). "
                "Зупини інший процес перед стартом. "
                f"Lock: {_PID_FILE}"
            )
        if old_pid and not _process_alive(old_pid):
            logger.warning("Знайдено застарілий lock (PID %s) — перезаписую", old_pid)

    _PID_FILE.write_text(str(pid), encoding="utf-8")
    atexit.register(release_instance_lock)


def release_instance_lock() -> None:
    if not _PID_FILE.exists():
        return
    try:
        if int(_PID_FILE.read_text(encoding="utf-8").strip()) == os.getpid():
            _PID_FILE.unlink(missing_ok=True)
    except (ValueError, OSError):
        pass


def _process_alive(pid: int) -> bool:
    if os.name == "nt":
        try:
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
