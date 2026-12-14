from __future__ import annotations

import re
from typing import Any

_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def persian_digits(value: Any) -> str:
    return str(value).translate(_DIGITS)


_COMPETITIONS = {
    "premier league": "لیگ برتر انگلیس",
    "england top division": "لیگ برتر انگلیس",
    "spain top division": "لالیگا",
    "italy top division": "سری آ ایتالیا",
    "germany top division": "بوندسلیگا",
    "france top division": "لیگ یک فرانسه",
    "fa cup": "جام حذفی انگلیس",
    "efl cup": "جام اتحادیه انگلیس",
    "carabao cup": "جام اتحادیه انگلیس",
    "league cup": "جام اتحادیه انگلیس",
    "laliga": "لالیگا",
    "la liga": "لالیگا",
    "primera division": "لالیگا",
    "copa del rey": "جام حذفی اسپانیا",
    "serie a": "سری آ ایتالیا",
    "coppa italia": "جام حذفی ایتالیا",
    "bundesliga": "بوندسلیگا",
    "dfb pokal": "جام حذفی آلمان",
    "dfb-pokal": "جام حذفی آلمان",
    "ligue 1": "لیگ یک فرانسه",
    "coupe de france": "جام حذفی فرانسه",
    "uefa champions league": "لیگ قهرمانان اروپا",
    "champions league": "لیگ قهرمانان اروپا",
    "uefa europa league": "لیگ اروپا",
    "europa league": "لیگ اروپا",
    "uefa conference league": "لیگ کنفرانس اروپا",
    "uefa europa conference league": "لیگ کنفرانس اروپا",
    "conference league": "لیگ کنفرانس اروپا",
}


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def competition_fa(name: str, fallback: str | None = None) -> str:
    raw = str(name or "").strip()
    normalized = _norm(raw)
    for key, value in _COMPETITIONS.items():
        if normalized == _norm(key) or _norm(key) in normalized:
            return value
    return fallback or raw or "رقابت نامشخص"


_STAGE_EXACT = {
    "preliminary": "مرحله مقدماتی",
    "preliminary round": "مرحله مقدماتی",
    "round 1": "دور اول",
    "first round": "دور اول",
    "round 2": "دور دوم",
    "second round": "دور دوم",
    "round 3": "دور سوم",
    "third round": "دور سوم",
    "round 4": "دور چهارم",
    "round 5": "دور پنجم",
    "round of 64": "یک‌شصت‌وچهارم نهایی",
    "round of 32": "یک‌شانزدهم نهایی",
    "round of 16": "یک‌هشتم نهایی",
    "quarterfinal": "یک‌چهارم نهایی",
    "quarterfinals": "یک‌چهارم نهایی",
    "quarter finals": "یک‌چهارم نهایی",
    "semi final": "نیمه‌نهایی",
    "semi finals": "نیمه‌نهایی",
    "semifinal": "نیمه‌نهایی",
    "semifinals": "نیمه‌نهایی",
    "final": "فینال",
    "league phase": "مرحله لیگ",
    "group stage": "مرحله گروهی",
    "playoff round": "مرحله پلی‌آف",
    "play off round": "مرحله پلی‌آف",
    "knockout playoff round": "پلی‌آف حذفی",
    "knockout play off round": "پلی‌آف حذفی",
    "knockout phase play offs": "پلی‌آف حذفی",
    "knockout phase playoffs": "پلی‌آف حذفی",
}


def stage_fa(name: str, round_label: str | None = None) -> str:
    candidates = [str(round_label or "").strip(), str(name or "").strip()]
    for raw in candidates:
        if not raw:
            continue
        normalized = _norm(raw)
        match = re.search(r"(?:matchday|match day)\s*(\d+)", raw, re.I)
        if match:
            return f"هفته {persian_digits(match.group(1))} مرحله لیگ"
        # Prefer exact, more-specific stage names before substring fallbacks.
        for key, value in _STAGE_EXACT.items():
            if normalized == key:
                return value
        for key, value in _STAGE_EXACT.items():
            if key in normalized:
                return value
        match = re.fullmatch(r"round\s*(\d+)", normalized)
        if match:
            return f"دور {persian_digits(match.group(1))}"
    return candidates[0] or candidates[1] or "مرحله نامشخص"
