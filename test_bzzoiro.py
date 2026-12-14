#!/usr/bin/env python3
"""One-off Bzzoiro 2025/26 standings and cup-stage test."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any
from datetime import date

import requests

from standings_renderer import render_standings, render_stage, send_photo
from translations import competition_fa, persian_digits, stage_fa

BASE = "https://sports.bzzoiro.com/api/v2"
SEASON_START = date.fromisoformat(os.getenv("SEASON_START", "2025-07-01"))
SEASON_END = date.fromisoformat(os.getenv("SEASON_END", "2026-07-31"))
API_KEY = os.getenv("BZZOIRO_API_KEY", "").strip()
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ARTIFACTS = Path("artifacts")
ARTIFACTS.mkdir(exist_ok=True)

# Search by country first; IDs are deliberately discovered at runtime.
DOMESTIC = [
    {"country": "England", "league": ["premier league"], "cups": [("FA Cup", ["fa cup"]), ("EFL Cup", ["efl cup", "carabao cup", "league cup"])]},
    {"country": "Spain", "league": ["laliga", "la liga", "primera division"], "cups": [("Copa del Rey", ["copa del rey"])]},
    {"country": "Italy", "league": ["serie a"], "cups": [("Coppa Italia", ["coppa italia"])]},
    {"country": "Germany", "league": ["bundesliga"], "cups": [("DFB-Pokal", ["dfb pokal", "dfb-pokal"])]},
    {"country": "France", "league": ["ligue 1"], "cups": [("Coupe de France", ["coupe de france"])]},
]
UEFA = [
    {"name": "Champions League", "aliases": ["uefa champions league", "champions league"]},
    {"name": "Europa League", "aliases": ["uefa europa league", "europa league"]},
    {"name": "Conference League", "aliases": ["uefa conference league", "conference league", "uefa europa conference league"]},
]


class BzzoiroError(RuntimeError):
    pass


def api_get(path: str, params: dict[str, Any] | None = None) -> Any:
    url = f"{BASE}/{path.lstrip('/')}"
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = requests.get(
                url,
                headers={"Authorization": f"Token {API_KEY}", "Accept": "application/json"},
                params=params or {},
                timeout=45,
            )
            if response.status_code == 429 and attempt < 3:
                retry_after = response.headers.get("Retry-After")
                try:
                    wait_seconds = max(1, int(retry_after)) if retry_after else 3 * (attempt + 1)
                except ValueError:
                    wait_seconds = 3 * (attempt + 1)
                print(f"[BZZOIRO] Rate limited; waiting {wait_seconds}s.")
                time.sleep(wait_seconds)
                continue
            if response.status_code >= 500 and attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            if response.status_code >= 400:
                excerpt = response.text[:700].replace("\n", " ")
                raise BzzoiroError(f"GET {response.url} -> HTTP {response.status_code}: {excerpt}")
            try:
                return response.json()
            except ValueError as exc:
                raise BzzoiroError(f"Non-JSON response from {response.url}") from exc
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_error = exc
            if attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise BzzoiroError(f"Connection failed after retries for {url}: {exc}") from exc
    raise BzzoiroError(f"API request failed: {last_error}")


def items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("results", "leagues", "seasons", "events", "standings"):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []


def all_pages(path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    query = dict(params or {})
    query.setdefault("limit", 200)
    query.setdefault("offset", 0)
    collected: list[dict[str, Any]] = []
    while True:
        payload = api_get(path, query)
        page = items(payload)
        collected.extend(page)
        if not isinstance(payload, dict):
            break
        next_url = payload.get("next")
        if not next_url:
            break
        # The API's next URL is trusted only for its query parameters; keep requests on our API host.
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(next_url)
        if parsed.netloc and parsed.netloc != "sports.bzzoiro.com":
            raise BzzoiroError(f"Unexpected pagination host: {parsed.netloc}")
        parsed_query = parse_qs(parsed.query)
        query = {k: v[-1] for k, v in parsed_query.items()}
        time.sleep(0.12)
    return collected


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def match_league(candidates: list[dict[str, Any]], aliases: list[str]) -> dict[str, Any] | None:
    normalized_aliases = [norm(x) for x in aliases]
    # Prefer exact normalized name, then a contained alias. Reject ambiguous weak matches.
    for alias in normalized_aliases:
        exact = [x for x in candidates if norm(str(x.get("name", ""))) == alias]
        if len(exact) == 1:
            return exact[0]
    for alias in normalized_aliases:
        partial = [x for x in candidates if alias in norm(str(x.get("name", "")))]
        if len(partial) == 1:
            return partial[0]
    return None


def season_in_window(season: dict[str, Any]) -> bool:
    start = season.get("start_date")
    end = season.get("end_date")
    try:
        start_d = date.fromisoformat(str(start)[:10]) if start else None
        end_d = date.fromisoformat(str(end)[:10]) if end else None
    except ValueError:
        return False
    if start_d and end_d:
        return start_d <= SEASON_END and end_d >= SEASON_START
    year = season.get("year")
    return str(year) in ("2025", "2026")


def resolve_season(league: dict[str, Any]) -> dict[str, Any]:
    league_id = league.get("id")
    if league_id is None:
        raise BzzoiroError(f"League has no ID: {league}")
    # The seasons endpoint returns the complete season list and does NOT accept
    # limit/offset. Pagination is supported on /leagues/ and /events/ instead.
    seasons_payload = api_get(f"leagues/{league_id}/seasons/")
    seasons = items(seasons_payload)
    candidates = [s for s in seasons if season_in_window(s)]
    if not candidates:
        names = [s.get("name") for s in seasons]
        raise BzzoiroError(f"No 2025/26 season for {league.get('name')} (available: {names[:12]})")
    # Prefer the season spanning the most of our target window.
    def score(s: dict[str, Any]) -> int:
        try:
            a = date.fromisoformat(str(s.get("start_date"))[:10])
            b = date.fromisoformat(str(s.get("end_date"))[:10])
            return (min(b, SEASON_END) - max(a, SEASON_START)).days
        except Exception:
            return 0
    return max(candidates, key=score)


def fetch_standings(league: dict[str, Any], season: dict[str, Any]) -> dict[str, Any]:
    return api_get(f"leagues/{league['id']}/standings/", {"season_id": season["id"]})


def extract_rows(payload: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
    groups = payload.get("groups")
    if isinstance(groups, list):
        out = []
        for group in groups:
            if isinstance(group, dict):
                name = str(group.get("name") or group.get("group_name") or "Group")
                rows = group.get("standings") or group.get("rows") or group.get("table") or []
                if isinstance(rows, list):
                    out.append((name, [r for r in rows if isinstance(r, dict)]))
        if out:
            return out
    rows = payload.get("standings")
    if isinstance(rows, list):
        return [("Overall", [r for r in rows if isinstance(r, dict)])]
    return []


def table_text(payload: dict[str, Any]) -> str:
    groups = extract_rows(payload)
    if not groups:
        return "No standings rows returned by API."
    lines: list[str] = []
    for group_name, rows in groups:
        if len(groups) > 1:
            lines.append(group_name)
        lines.append("Pos  Team                         P  W  D  L  GF GA GD  Pts")
        lines.append("-" * 67)
        for row in rows:
            name = str(row.get("team_name") or row.get("name") or "Unknown")
            name = name[:27]
            played = row.get("played", row.get("matches", "—"))
            won = row.get("won", "—")
            drawn = row.get("drawn", "—")
            lost = row.get("lost", "—")
            gf = row.get("gf", row.get("goals_for", "—"))
            ga = row.get("ga", row.get("goals_against", "—"))
            gd = row.get("gd", (int(gf) - int(ga)) if str(gf).lstrip("-").isdigit() and str(ga).lstrip("-").isdigit() else "—")
            pts = row.get("pts", row.get("points", "—"))
            pos = row.get("position", row.get("rank", "—"))
            lines.append(f"{str(pos):>3}  {name:<27} {str(played):>2} {str(won):>2} {str(drawn):>2} {str(lost):>2} {str(gf):>3} {str(ga):>2} {str(gd):>3} {str(pts):>4}")
        lines.append("")
    return "\n".join(lines).strip()


def stage_list(season: dict[str, Any]) -> list[dict[str, Any]]:
    stages = season.get("stages")
    return [s for s in stages if isinstance(s, dict)] if isinstance(stages, list) else []


def is_league_phase(stage: dict[str, Any]) -> bool:
    slug = norm(str(stage.get("stage", "")))
    name = norm(str(stage.get("stage_name", "")))
    return slug in ("league phase", "regular season", "group stage") or name in ("league phase", "regular season", "group stage")


def fetch_stage_events(league: dict[str, Any], season: dict[str, Any], stage: dict[str, Any]) -> list[dict[str, Any]]:
    return all_pages("events/", {
        "league_id": league["id"],
        "season_id": season["id"],
        "stage": stage["stage"],
        "status": "finished",
        "limit": 200,
    })



def skip_stage(stage: dict[str, Any], kind: str, season: dict[str, Any] | None = None) -> bool:
    slug = norm(str(stage.get("stage") or ""))
    name = norm(str(stage.get("stage_name") or ""))
    if kind == "domestic-cup":
        return (
            slug in {"preliminary", "preliminary round", "round 1", "first round"}
            or name in {"preliminary", "preliminary round", "round 1", "first round"}
        )
    if kind == "uefa":
        stages = stage_list(season or {})
        phase_index = next(
            (i for i, item in enumerate(stages) if is_league_phase(item)),
            None,
        )
        if phase_index is not None:
            current_slug = str(stage.get("stage") or "")
            current_index = next(
                (i for i, item in enumerate(stages) if str(item.get("stage") or "") == current_slug),
                None,
            )
            # Only stages before the league phase are excluded. The post-league
            # playoff round is a real knockout stage and must be published.
            return current_index is not None and current_index < phase_index
        # If the season metadata has no league-phase marker, exclude only clearly
        # named preliminary/qualification rounds; never blanket-skip playoffs.
        return (
            slug.startswith("qualification")
            or name.startswith("qualification")
            or slug.startswith("preliminary")
            or name.startswith("preliminary")
        )
    return False


def zones_for_group(payload: dict[str, Any], group_name: str) -> list[dict[str, Any]]:
    zones = payload.get("zones")
    if isinstance(zones, list):
        return [z for z in zones if isinstance(z, dict)]
    if isinstance(zones, dict):
        selected = zones.get(group_name)
        if isinstance(selected, list):
            return [z for z in selected if isinstance(z, dict)]
    return []


def score_pair(event: dict[str, Any]) -> tuple[int, int] | None:
    home = event.get("home_score", event.get("home_goals"))
    away = event.get("away_score", event.get("away_goals"))
    if home is None or away is None:
        score = event.get("score")
        if isinstance(score, dict):
            home, away = score.get("home"), score.get("away")
    try:
        if home is None or away is None:
            return None
        home_value, away_value = int(home), int(away)
        extra = event.get("extra_time_score")
        if isinstance(extra, dict):
            extra_home = extra.get("home", extra.get("home_score"))
            extra_away = extra.get("away", extra.get("away_score"))
            if extra_home is not None and extra_away is not None:
                home_value += int(extra_home)
                away_value += int(extra_away)
        return home_value, away_value
    except (TypeError, ValueError):
        return None


def team_id(event: dict[str, Any], side: str) -> str | None:
    value = event.get(f"{side}_team_id")
    team = event.get(f"{side}_team") or event.get(side)
    if value is None and isinstance(team, dict):
        value = team.get("id") or team.get("team_id")
    return str(value) if value is not None else None


def enrich_knockout_events(league: dict[str, Any], stage: dict[str, Any], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    slug = norm(str(stage.get("stage") or ""))
    two_leg_candidates = {"round of 16", "quarterfinals", "quarter finals", "semifinals", "semi finals", "playoff", "playoffs", "playoff round", "knockout playoff", "knockout playoffs"}
    if slug not in two_leg_candidates:
        return events

    enriched: list[dict[str, Any]] = []
    for event in events:
        event_id = event.get("id")
        current = dict(event)
        if event_id is not None:
            try:
                detail = api_get(f"events/{event_id}/")
                if isinstance(detail, dict) and isinstance(detail.get("event"), dict):
                    detail = detail["event"]
                if isinstance(detail, dict):
                    current.update(detail)
            except Exception as exc:
                print(f"[WARN] Match detail {event_id} unavailable: {exc}", file=sys.stderr)
        enriched.append(current)

    by_id = {str(event.get("id")): event for event in enriched if event.get("id") is not None}
    second_leg_ids = {str(event.get("previous_leg_event_id")) for event in enriched if event.get("previous_leg_event_id") is not None}
    for event in enriched:
        event_id = str(event.get("id") or "")
        previous_id = event.get("previous_leg_event_id")
        if previous_id is not None:
            event["_leg_label"] = "بازی برگشت"
            first_leg = by_id.get(str(previous_id))
            if first_leg is None:
                try:
                    first_leg = api_get(f"events/{previous_id}/")
                    if isinstance(first_leg, dict) and isinstance(first_leg.get("event"), dict):
                        first_leg = first_leg["event"]
                except Exception as exc:
                    print(f"[WARN] First leg {previous_id} unavailable: {exc}", file=sys.stderr)
                    first_leg = None
            current_score = score_pair(event)
            first_score = score_pair(first_leg) if isinstance(first_leg, dict) else None
            if current_score and first_score:
                current_home_id, current_away_id = team_id(event, "home"), team_id(event, "away")
                first_home_id, first_away_id = team_id(first_leg, "home"), team_id(first_leg, "away")
                if current_home_id and current_away_id and first_home_id and first_away_id:
                    if current_home_id == first_home_id and current_away_id == first_away_id:
                        first_for_home, first_for_away = first_score
                    elif current_home_id == first_away_id and current_away_id == first_home_id:
                        first_for_home, first_for_away = first_score[1], first_score[0]
                    else:
                        first_for_home = first_for_away = None
                    if first_for_home is not None:
                        event["_aggregate"] = {
                            "home": current_score[0] + first_for_home,
                            "away": current_score[1] + first_for_away,
                        }
        elif event_id in second_leg_ids:
            event["_leg_label"] = "بازی رفت"
    return enriched


def event_result(event: dict[str, Any]) -> str:
    def team_name(side: str) -> str:
        value = event.get(f"{side}_team_name")
        if isinstance(value, str) and value:
            return value
        team = event.get(f"{side}_team")
        if isinstance(team, dict):
            return str(team.get("name") or team.get("short_name") or side.title())
        if isinstance(team, str) and team:
            return team
        return side.title()

    home = team_name("home")
    away = team_name("away")
    hs = event.get("home_score")
    aws = event.get("away_score")
    if hs is None or aws is None:
        score = "vs"
    else:
        score = f"{hs}-{aws}"
        et = event.get("extra_time_score")
        pens = event.get("penalty_shootout")
        if et:
            score += f" ET:{json.dumps(et, ensure_ascii=False) if isinstance(et, (dict, list)) else et}"
        if pens:
            score += f" pens:{json.dumps(pens, ensure_ascii=False) if isinstance(pens, (dict, list)) else pens}"
    round_label = event.get("round_label") or event.get("round_name") or ""
    if not round_label and event.get("round_number") is not None:
        round_label = f"Round {event['round_number']}"
    return f"{round_label + ' | ' if round_label else ''}{home} {score} {away}"


def split_message(text: str, limit: int = 3700) -> list[str]:
    chunks: list[str] = []
    current = ""
    for line in text.splitlines():
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit and current:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def telegram_send(text: str) -> None:
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    for chunk in split_message(text):
        # Honor Telegram flood-control responses instead of aborting immediately.
        for attempt in range(6):
            response = requests.post(url, json={
                "chat_id": TG_CHAT,
                "text": chunk,
                "disable_web_page_preview": True,
            }, timeout=30)
            try:
                payload = response.json()
            except ValueError:
                payload = {}
            if response.ok and payload.get("ok"):
                break
            retry_after = (payload.get("parameters") or {}).get("retry_after")
            if response.status_code == 429 and retry_after is not None and attempt < 5:
                wait_seconds = max(1, int(retry_after)) + 1
                print(f"[TELEGRAM] Rate limited; waiting {wait_seconds}s before retry.")
                time.sleep(wait_seconds)
                continue
            raise RuntimeError(
                f"Telegram send failed: HTTP {response.status_code} {response.text[:500]}"
            )
        # Stay below Telegram's normal per-chat message rate.
        time.sleep(1.1)


def main() -> int:
    missing = [name for name, value in (
        ("BZZOIRO_API_KEY", API_KEY),
        ("TELEGRAM_BOT_TOKEN", TG_TOKEN),
        ("TELEGRAM_CHAT_ID", TG_CHAT),
    ) if not value]
    if missing:
        raise BzzoiroError("Missing GitHub secrets/environment variables: " + ", ".join(missing))

    report: dict[str, Any] = {
        "season_window": {"start": str(SEASON_START), "end": str(SEASON_END)},
        "competitions": [],
        "errors": [],
    }

    def process(label: str, league: dict[str, Any] | None, kind: str) -> None:
        if not league:
            report["errors"].append(f"{label}: competition not found in Bzzoiro league directory")
            return
        try:
            season = resolve_season(league)
            entry: dict[str, Any] = {
                "label": label,
                "kind": kind,
                "league_id": league.get("id"),
                "league_name": league.get("name"),
                "season_id": season.get("id"),
                "season_name": season.get("name"),
                "stages": stage_list(season),
            }
            # Record the resolved competition even if Telegram delivery later fails.
            report["competitions"].append(entry)
            season_fa = persian_digits(f"{SEASON_START.year}/{SEASON_END.year}")
            header = f"{label} | {season.get('name')} | league_id={league.get('id')} season_id={season.get('id')}"
            if kind in ("domestic-league", "uefa"):
                standings = fetch_standings(league, season)
                groups = extract_rows(standings)
                entry["standings_row_count"] = sum(len(rows) for _, rows in groups)
                entry["standings_groups"] = [
                    {"group": group_name, "row_count": len(rows)}
                    for group_name, rows in groups
                ]
                if not groups:
                    raise BzzoiroError("Standings endpoint returned no recognizable table rows.")
                for group_index, (group_name, rows) in enumerate(groups, start=1):
                    safe_group = re.sub(r"[^A-Za-z0-9_-]+", "_", group_name).strip("_") or str(group_index)
                    output = ARTIFACTS / "posters" / f"{safe_group}_{league.get('id')}.jpg"
                    group_fa = "جدول کلی" if group_name.lower() == "overall" else (
                        f"گروه {group_name[-1]}" if group_name.lower().startswith("group ") else group_name
                    )
                    competition_fa_name = competition_fa(label)
                    poster = render_standings(
                        competition_fa_name,
                        season_fa,
                        group_fa,
                        rows,
                        output,
                        zones=zones_for_group(standings, group_name),
                    )
                    caption = f"📊 جدول {competition_fa_name} | {group_fa} | فصل {season_fa}\n🧠⚽️ @Hooshball"
                    send_photo(poster, caption, TG_TOKEN, TG_CHAT)
                entry["standings_posters_sent"] = len(groups)
            else:
                stage_summaries = []
                for stage in stage_list(season):
                    slug = stage.get("stage")
                    if not slug or skip_stage(stage, kind, season):
                        continue
                    events = fetch_stage_events(league, season, stage)
                    events = enrich_knockout_events(league, stage, events)
                    translated_stage = stage_fa(str(stage.get("stage_name") or slug))
                    for event in events:
                        event["_round_fa"] = stage_fa(str(stage.get("stage_name") or slug), str(event.get("round_label") or ""))
                    stage_summaries.append({
                        "stage": slug,
                        "stage_name": stage.get("stage_name"),
                        "event_count": len(events),
                    })
                    if events:
                        safe_stage = re.sub(r"[^A-Za-z0-9_-]+", "_", str(slug)).strip("_") or "stage"
                        output = ARTIFACTS / "posters" / f"{safe_stage}_{league.get('id')}.jpg"
                        competition_fa_name = competition_fa(label)
                        round_names = sorted({event.get("_round_fa") for event in events if event.get("_round_fa")})
                        round_caption = "، ".join(round_names) if round_names else translated_stage
                        caption = f"🏆 {competition_fa_name} | مرحله: {translated_stage} | فصل {season_fa}\n🧠⚽️ @Hooshball"
                        for poster in render_stage(competition_fa_name, season_fa, translated_stage, events, output):
                            send_photo(poster, caption, TG_TOKEN, TG_CHAT)
                entry["stage_results"] = stage_summaries
                entry["stage_posters_sent"] = sum((stage["event_count"] + 9) // 10 for stage in stage_summaries if stage["event_count"] > 0)
        except Exception as exc:
            report["errors"].append(f"{label}: {type(exc).__name__}: {exc}")
            print(f"[ERROR] {label}: {exc}", file=sys.stderr)

    # Domestic leagues and cups, resolving each country directory once.
    for spec in DOMESTIC:
        try:
            country_leagues = all_pages("leagues/", {"country": spec["country"], "limit": 200})
        except Exception as exc:
            report["errors"].append(f"{spec['country']} league directory: {exc}")
            continue
        league = match_league(country_leagues, spec["league"])
        process(f"{spec['country']} top division", league, "domestic-league")
        for cup_label, cup_aliases in spec["cups"]:
            cup = match_league(country_leagues, cup_aliases)
            process(f"{spec['country']} {cup_label}", cup, "domestic-cup")

    # UEFA competitions are often listed under a European confederation rather than a country.
    try:
        all_leagues = all_pages("leagues/", {"limit": 200})
        for spec in UEFA:
            league = match_league(all_leagues, spec["aliases"])
            if not league:
                report["errors"].append(f"{spec['name']}: not found in global league directory")
                continue
            process(spec["name"], league, "uefa")
            # Also retrieve every non-main-stage round for the UEFA tournament.
            # The league-phase table was already sent above.
            try:
                season = resolve_season(league)
                season_fa = persian_digits(f"{SEASON_START.year}/{SEASON_END.year}")
                stage_summaries = []
                for stage in stage_list(season):
                    if is_league_phase(stage) or skip_stage(stage, "uefa", season):
                        continue
                    slug = stage.get("stage")
                    if not slug:
                        continue
                    events = fetch_stage_events(league, season, stage)
                    events = enrich_knockout_events(league, stage, events)
                    translated_stage = stage_fa(str(stage.get("stage_name") or slug))
                    for event in events:
                        event["_round_fa"] = stage_fa(str(stage.get("stage_name") or slug), str(event.get("round_label") or ""))
                    stage_summaries.append({
                        "stage": slug,
                        "stage_name": stage.get("stage_name"),
                        "event_count": len(events),
                    })
                    if events:
                        safe_stage = re.sub(r"[^A-Za-z0-9_-]+", "_", str(slug)).strip("_") or "stage"
                        output = ARTIFACTS / "posters" / f"{safe_stage}_{league.get('id')}.jpg"
                        competition_fa_name = competition_fa(spec["name"])
                        round_names = sorted({event.get("_round_fa") for event in events if event.get("_round_fa")})
                        round_caption = "، ".join(round_names) if round_names else translated_stage
                        caption = f"🏆 {competition_fa_name} | راند: {round_caption} | مرحله: {translated_stage} | فصل {season_fa}"
                        for poster in render_stage(competition_fa_name, season_fa, translated_stage, events, output):
                            send_photo(poster, caption, TG_TOKEN, TG_CHAT)
                matching_entry = next(
                    (item for item in reversed(report["competitions"]) if item.get("label") == spec["name"]),
                    None,
                )
                if matching_entry is not None:
                    matching_entry["knockout_stages"] = stage_summaries
                    matching_entry["knockout_posters_sent"] = sum(
                        (stage["event_count"] + 9) // 10
                        for stage in stage_summaries
                        if stage["event_count"] > 0
                    )
            except Exception as exc:
                report["errors"].append(f"{spec['name']} knockout stages: {exc}")
    except Exception as exc:
        report["errors"].append(f"UEFA directory: {exc}")

    report_path = ARTIFACTS / "test_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_lines = [
        "# Bzzoiro 2025/26 test report",
        "",
        f"Window: {SEASON_START} to {SEASON_END}",
        "",
        f"Competitions processed: {len(report['competitions'])}",
        "",
        "## Results",
    ]
    for item in report["competitions"]:
        md_lines.append(f"- {item['label']}: {item.get('season_name')} (league {item.get('league_id')}, season {item.get('season_id')})")
        if "standings_row_count" in item:
            md_lines.append(f"  - standings rows: {item['standings_row_count']}")
        for stage in item.get("stage_results", item.get("knockout_stages", [])):
            md_lines.append(f"  - {stage.get('stage_name') or stage.get('stage')}: {stage.get('event_count')} events")
    if report["errors"]:
        md_lines += ["", "## Errors"] + [f"- {error}" for error in report["errors"]]
    (ARTIFACTS / "test_report.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print((ARTIFACTS / "test_report.md").read_text(encoding="utf-8"))

    # Any discovery/API error makes the test fail after preserving the report.
    if report["errors"]:
        telegram_send("Bzzoiro 2025/26 test completed with errors:\n\n" + "\n".join(report["errors"]))
        return 1
    telegram_send("Bzzoiro 2025/26 test completed successfully. Full machine-readable report is attached as a GitHub Actions artifact.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
