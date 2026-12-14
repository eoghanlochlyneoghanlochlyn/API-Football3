from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont, features

from translations import persian_digits

WIDTH = 1600
BG = "#0B1220"
PANEL = "#121D2E"
PANEL_ALT = "#172438"
TEXT = "#F4F7FB"
MUTED = "#A9B6C8"
ACCENT = "#42C7A5"
LINE = "#26364B"
ZONE_COLORS = {"qualification": "#238B70", "promotion": "#2878B5", "playoff": "#B9852D", "relegation": "#B84A5A", "other": "#66758A"}
ZONE_KEY_COLORS = {"cl": "#238B70", "ucl": "#238B70", "elq": "#2878B5", "uel": "#2878B5", "ecl": "#8A63C7", "uecl": "#8A63C7", "rel": "#B84A5A", "promo": "#2878B5"}
LOGO_URL = "https://raw.githubusercontent.com/eoghanlochlyneoghanlochlyn/API-Football/main/src/assets/hooshball_logo.jpg"
FONT_URLS = {
    "regular": "https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/fonts/ttf/Vazirmatn-Regular.ttf",
    "bold": "https://cdn.jsdelivr.net/gh/rastikerdar/vazirmatn@v33.003/fonts/ttf/Vazirmatn-Bold.ttf",
}
ASSETS = Path("assets")
TEAM_LOGOS = Path("artifacts/team_logos")
ASSETS.mkdir(exist_ok=True)
TEAM_LOGOS.mkdir(parents=True, exist_ok=True)
_font_cache: dict[tuple[int, bool], ImageFont.ImageFont] = {}


def _raqm() -> bool:
    try:
        return features.check_feature("raqm")
    except Exception:
        return False


def _font(size: int, bold: bool = False):
    key = (size, bold)
    if key in _font_cache:
        return _font_cache[key]
    weight = "bold" if bold else "regular"
    path = ASSETS / f"Vazirmatn-{weight}.ttf"
    if not path.exists():
        try:
            response = requests.get(FONT_URLS[weight], timeout=20)
            response.raise_for_status()
            if len(response.content) > 20000:
                path.write_bytes(response.content)
        except Exception as exc:
            print(f"[RENDER] Font download failed: {exc}")
    try:
        if path.exists():
            layout = ImageFont.Layout.RAQM if _raqm() else ImageFont.Layout.BASIC
            font = ImageFont.truetype(str(path), size, layout_engine=layout)
        else:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
                if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                size,
            )
    except Exception:
        font = ImageFont.load_default()
    _font_cache[key] = font
    return font


def _contains_fa(value: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in value)


def _draw(draw, xy, value: Any, size: int, fill=TEXT, bold=False, anchor="mm", direction=None):
    text = str(value if value is not None else "—")
    if direction is None:
        direction = "rtl" if _contains_fa(text) else "ltr"
    kwargs = {"font": _font(size, bold), "fill": fill, "anchor": anchor}
    if _raqm():
        kwargs["direction"] = direction
        if direction == "rtl":
            kwargs["language"] = "fa"
    draw.text(xy, text, **kwargs)


def _rounded(draw, box, fill, outline=LINE, radius=22, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _download_image(url: str, path: Path) -> Image.Image | None:
    if not url:
        return None
    try:
        if not path.exists():
            response = requests.get(url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            if not response.content:
                return None
            path.write_bytes(response.content)
        with Image.open(path) as source:
            if source.width <= 1 or source.height <= 1:
                return None
            return source.convert("RGBA")
    except Exception as exc:
        print(f"[RENDER] Image unavailable ({url}): {exc}")
        return None


def _brand_logo() -> Image.Image | None:
    path = ASSETS / "hooshball_logo.jpg"
    logo = _download_image(LOGO_URL, path)
    if logo:
        logo.thumbnail((112, 112), Image.Resampling.LANCZOS)
    return logo


def _team_parts(row: dict[str, Any], side: str | None = None) -> tuple[str, str, str]:
    if side:
        team = row.get(f"{side}_team") or row.get(side)
        fallback_name = row.get(f"{side}_team_name") or row.get(f"{side}_name") or "Unknown"
        fallback_logo = row.get(f"{side}_team_logo") or ""
    else:
        team = row.get("team") if isinstance(row.get("team"), dict) else row
        fallback_name = row.get("team_name") or row.get("name") or "Unknown"
        fallback_logo = row.get("logo") or row.get("logo_url") or ""

    if isinstance(team, dict):
        name = str(
            team.get("name") or team.get("team_name") or team.get("short_name")
            or fallback_name
        )
        fallback_id = row.get(f"{side}_team_id") if side else row.get("team_id")
        team_id = str(team.get("id") or team.get("team_id") or fallback_id or "")
        logo = str(
            team.get("logo") or team.get("logo_url") or team.get("image")
            or team.get("crest") or team.get("badge") or fallback_logo
        )
        if not logo and team_id.isdigit():
            logo = f"https://sports.bzzoiro.com/img/team/{team_id}/?bg=transparent"
        return name, team_id, logo
    fallback_id = row.get(f"{side}_team_id") if side else row.get("team_id")
    team_id = str(fallback_id or "")
    logo = fallback_logo
    if not logo and team_id.isdigit():
        logo = f"https://sports.bzzoiro.com/img/team/{team_id}/?bg=transparent"
    if isinstance(team, str) and team:
        return team, team_id, logo
    return str(fallback_name), team_id, logo

def _paste_team_logo(image: Image.Image, url: str, team_id: str, x: int, y: int, size: int = 54):
    if not url:
        return
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", team_id or str(abs(hash(url))))
    logo = _download_image(url, TEAM_LOGOS / f"{safe}.img")
    if logo:
        logo.thumbnail((size, size), Image.Resampling.LANCZOS)
        image.alpha_composite(logo, (int(x - logo.width / 2), int(y - logo.height / 2)))


def _header(image: Image.Image, title: str, subtitle: str):
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, WIDTH, 12), fill=ACCENT)
    logo = _brand_logo()
    if logo:
        image.alpha_composite(logo, (76, 48))
    _draw(draw, (WIDTH - 84, 82), title, 54, TEXT, True, "ra")
    _draw(draw, (WIDTH - 84, 154), subtitle, 25, MUTED, False, "ra")
    draw.line((76, 218, WIDTH - 76, 218), fill=LINE, width=3)
    return draw


def _footer(draw, height: int):
    draw.line((76, height - 108, WIDTH - 76, height - 108), fill=LINE, width=2)
    _draw(draw, (WIDTH // 2, height - 58), "@Hooshball", 26, ACCENT, True)


def _value(row: dict[str, Any], *keys: str, default="—"):
    for key in keys:
        value = row.get(key)
        if value is not None and value != "":
            return value
    return default




def _zone_color(row: dict[str, Any]) -> str | None:
    zone = row.get("zone")
    if not isinstance(zone, dict):
        return None
    supplied = zone.get("color") or zone.get("colour") or zone.get("hex") or zone.get("color_hex")
    if isinstance(supplied, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", supplied):
        return supplied
    key_color = ZONE_KEY_COLORS.get(str(zone.get("key") or "").lower())
    if key_color:
        return key_color
    kind = str(zone.get("type") or "").lower()
    label = str(zone.get("label") or "").lower()
    if kind == "qualification":
        if "champions league" in label:
            return "#238B70"
        if "conference league" in label:
            return "#8A63C7"
        if "europa league" in label:
            return "#2878B5"
    return ZONE_COLORS.get(kind)


def _zone_label(zone: dict[str, Any]) -> str:
    kind = str(zone.get("type") or "").lower()
    label = str(zone.get("label") or "")
    if kind == "qualification":
        lowered = label.lower()
        if "champions league" in lowered:
            return "سهمیه لیگ قهرمانان"
        if "conference league" in lowered:
            return "سهمیه لیگ کنفرانس"
        if "europa league" in lowered:
            return "سهمیه لیگ اروپا"
        return "سهمیه اروپایی"
    return {"promotion": "صعود مستقیم", "playoff": "پلی‌آف صعود", "relegation": "محدوده سقوط", "other": label or "سایر"}.get(kind, label or kind)


def render_standings(
    competition: str,
    season: str,
    group_name: str,
    rows: list[dict[str, Any]],
    output: Path,
    zones: list[dict[str, Any]] | None = None,
) -> Path:
    if not rows:
        raise ValueError(f"No rows to render for {competition} / {group_name}")
    row_h = 78
    legend = [z for z in (zones or []) if isinstance(z, dict)]
    legend_rows = (len(legend) + 3) // 4
    legend_height = 64 + legend_rows * 42 if legend else 0
    height = max(760, 310 + len(rows) * row_h + legend_height + 150)
    image = Image.new("RGBA", (WIDTH, height), BG)
    draw = _header(image, f"جدول {competition}", f"{persian_digits(season)}  •  {group_name}" if group_name else persian_digits(season))

    x0, x1 = 76, WIDTH - 76
    top = 258
    columns = [
        ("rank", "#", 82), ("team", "TEAM", 520), ("played", "P", 100),
        ("won", "W", 100), ("drawn", "D", 100), ("lost", "L", 100),
        ("gf", "GF", 105), ("ga", "GA", 105), ("gd", "GD", 105), ("points", "PTS", 125),
    ]
    total_w = sum(col[2] for col in columns)
    if total_w > x1 - x0:
        raise ValueError("Standings columns exceed poster width.")
    left = (WIDTH - total_w) // 2
    _rounded(draw, (left, top, left + total_w, top + 68), PANEL_ALT, radius=16)
    x = left
    for key, label, width in columns:
        cx = x + width / 2
        _draw(draw, (cx, top + 34), label, 24, ACCENT if key == "points" else TEXT, True)
        x += width

    y = top + 78
    for index, row in enumerate(rows):
        fill = PANEL if index % 2 == 0 else PANEL_ALT
        zone_color = _zone_color(row)
        _rounded(draw, (left, y, left + total_w, y + row_h - 7), fill, outline=zone_color or fill, radius=12, width=2 if zone_color else 1)
        if zone_color:
            draw.rounded_rectangle((left + 2, y + 5, left + 11, y + row_h - 12), radius=4, fill=zone_color)
        x = left
        team_name, team_id, team_logo = _team_parts(row)
        for key, _, width in columns:
            cx = x + width / 2
            if key == "team":
                _paste_team_logo(image, team_logo, team_id, int(x + 44), int(y + row_h / 2 - 4), 48)
                _draw(draw, (x + width - 18, y + row_h / 2 - 4), team_name[:34], 26, TEXT, True, "rm")
            elif key == "rank":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "position", "rank", "place", default=index + 1), 25, zone_color or MUTED, True)
            elif key == "played":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "played", "matches", "played_matches"), 24)
            elif key == "won":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "won", "wins"), 24)
            elif key == "drawn":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "drawn", "draws"), 24)
            elif key == "lost":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "lost", "losses"), 24)
            elif key == "gf":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "gf", "goals_for", "goalsFor"), 24)
            elif key == "ga":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "ga", "goals_against", "goalsAgainst"), 24)
            elif key == "gd":
                gd = _value(row, "gd", "goal_difference", "goalDiff", default=None)
                if gd is None:
                    gf = _value(row, "gf", "goals_for", default=None)
                    ga = _value(row, "ga", "goals_against", default=None)
                    try:
                        gd = int(gf) - int(ga)
                    except (TypeError, ValueError):
                        gd = "—"
                _draw(draw, (cx, y + row_h / 2 - 4), gd, 24)
            elif key == "points":
                _draw(draw, (cx, y + row_h / 2 - 4), _value(row, "pts", "points", "total_points"), 26, ACCENT, True)
            x += width
        y += row_h
    if legend:
        legend_top = y + 8
        _draw(draw, (WIDTH // 2, legend_top + 12), "راهنمای رنگ محدوده‌ها", 21, MUTED, True)
        for index, zone in enumerate(legend):
            row_index, col_index = divmod(index, 4)
            right = WIDTH - 90 - col_index * 360
            center_y = legend_top + 52 + row_index * 42
            color = _zone_color({"zone": zone}) or ZONE_COLORS["other"]
            _draw(draw, (right - 28, center_y), _zone_label(zone), 18, TEXT, False, "ra")
            draw.ellipse((right - 260, center_y - 8, right - 244, center_y + 8), fill=color)
    _footer(draw, height)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output, quality=94)
    return output


def _pair(value: Any) -> tuple[Any, Any] | None:
    if isinstance(value, dict):
        home = value.get("home", value.get("home_score"))
        away = value.get("away", value.get("away_score"))
        if home is not None and away is not None:
            return home, away
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return value[0], value[1]
    return None


def _event_score(event: dict[str, Any]) -> str:
    home = _value(event, "home_score", "home_goals", "score_home", default=None)
    away = _value(event, "away_score", "away_goals", "score_away", default=None)
    if home is None or away is None:
        pair = _pair(event.get("score"))
        if pair:
            home, away = pair
    if home is None or away is None:
        return "— : —"
    extra = _pair(event.get("extra_time_score"))
    if extra:
        try:
            home, away = int(home) + int(extra[0]), int(away) + int(extra[1])
        except (TypeError, ValueError):
            pass
    # Teams are arranged for Persian reading: home on the RIGHT, away on
    # the LEFT. The score is drawn LTR, so put away's score first (left)
    # and home's score second (right) to keep each number beside its team.
    result = f"{away} : {home}"
    penalties = _pair(event.get("penalty_shootout") or event.get("penalty_score") or event.get("penalties"))
    if penalties:
        result += f"  (پنالتی {penalties[1]} - {penalties[0]})"
    aggregate = _pair(event.get("_aggregate"))
    if aggregate:
        result += f"  (مجموع {aggregate[1]} - {aggregate[0]})"
    return persian_digits(result)


def _draw_score(draw, xy, event: dict[str, Any]) -> None:
    # Explicit LTR base direction prevents Persian digits from swapping sides.
    _draw(draw, xy, _event_score(event), 30, ACCENT, True, direction="ltr")


def _rtl_team_positions() -> tuple[int, int, int, int]:
    """Return home-logo, away-logo, home-label and away-label x positions."""
    return WIDTH - 260, 260, WIDTH - 315, 315


def render_stage(
    competition: str,
    season: str,
    stage_name: str,
    events: list[dict[str, Any]],
    output: Path,
) -> list[Path]:
    row_h = 112
    per_page = 10
    pages = [events[i:i + per_page] for i in range(0, len(events), per_page)] or [[]]
    output.parent.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for page_index, page in enumerate(pages, start=1):
        height = max(650, 310 + len(page) * row_h + 130)
        image = Image.new("RGBA", (WIDTH, height), BG)
        page_suffix = f"  •  {page_index}/{len(pages)}" if len(pages) > 1 else ""
        draw = _header(image, competition, f"{season}  •  {stage_name}{page_suffix}")
        y = 258
        for index, event in enumerate(page):
            _rounded(draw, (76, y, WIDTH - 76, y + row_h - 10), PANEL if index % 2 == 0 else PANEL_ALT, radius=18)
            home, home_id, home_logo = _team_parts(event, "home")
            away, away_id, away_logo = _team_parts(event, "away")
            # Persian poster reading order: home team on the right, away team on the left.
            home_logo_x, away_logo_x, home_text_x, away_text_x = _rtl_team_positions()
            _paste_team_logo(image, home_logo, home_id, home_logo_x, y + 50, 62)
            _paste_team_logo(image, away_logo, away_id, away_logo_x, y + 50, 62)
            _draw(draw, (home_text_x, y + 50), home[:28], 29, TEXT, True, "rm")
            _draw(draw, (away_text_x, y + 50), away[:28], 29, TEXT, True, "lm")
            _draw_score(draw, (WIDTH // 2, y + 47), event)
            detail_parts = []
            if event.get("_leg_label"):
                detail_parts.append(str(event["_leg_label"]))
            round_label = str(event.get("_round_fa") or event.get("round_label") or event.get("round_name") or event.get("round_number") or "")
            if round_label:
                detail_parts.append(round_label)
            if detail_parts:
                _draw(draw, (WIDTH // 2, y + 86), "  •  ".join(detail_parts), 18, MUTED)
            y += row_h
        _footer(draw, height)
        target = output if len(pages) == 1 else output.with_name(f"{output.stem}_p{page_index}{output.suffix}")
        image.convert("RGB").save(target, quality=94)
        outputs.append(target)
    return outputs


def send_photo(path: Path, caption: str, token: str, chat_id: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    for attempt in range(6):
        with path.open("rb") as photo:
            response = requests.post(
                url,
                data={"chat_id": chat_id, "caption": caption[:1000]},
                files={"photo": (path.name, photo, "image/jpeg")},
                timeout=60,
            )
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.ok and payload.get("ok"):
            time.sleep(1.1)
            return
        retry_after = (payload.get("parameters") or {}).get("retry_after")
        if response.status_code == 429 and retry_after is not None and attempt < 5:
            wait_seconds = max(1, int(retry_after)) + 1
            print(f"[TELEGRAM] Photo rate limited; waiting {wait_seconds}s.")
            time.sleep(wait_seconds)
            continue
        raise RuntimeError(f"Telegram photo send failed: HTTP {response.status_code} {response.text[:500]}")
    raise RuntimeError("Telegram photo send exhausted retries.")
