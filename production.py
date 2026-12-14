#!/usr/bin/env python3
"""Scheduled Bzzoiro standings and knockout publisher."""
from __future__ import annotations
import hashlib, json, os, re, sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import test_bzzoiro as core
from state_store import load_state, save_state, persist_state_to_github, reserve_delivery, finish_delivery, mark_unchanged
from standings_renderer import render_standings, render_stage, send_photo
from translations import competition_fa, persian_digits, stage_fa

TZ_NAME=os.getenv("TIMEZONE","Asia/Tehran")
LOCAL_TZ=ZoneInfo(TZ_NAME)
ARTIFACTS=Path("artifacts")
POSTERS=ARTIFACTS/"posters"
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
CHAT=os.getenv("TELEGRAM_CHAT_ID","").strip()
TERMINAL={"finished","cancelled","canceled"}

def log(report,key,status,message,**extra):
    report["activity"].append({"at":datetime.now(LOCAL_TZ).isoformat(),"key":key,"status":status,"message":message,**extra})
    print(f"[{status.upper()}] {key}: {message}")

def digest(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str)
    return hashlib.sha256(raw.encode()).hexdigest()

def status_of(event):
    value=event.get("status")
    if isinstance(value,dict): value=value.get("name") or value.get("status")
    return str(value or "unknown").strip().lower()

def event_datetime(event):
    raw=event.get("event_date") or event.get("date") or event.get("start_time")
    if not raw: return None
    try: dt=datetime.fromisoformat(str(raw).replace("Z","+00:00"))
    except ValueError: return None
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LOCAL_TZ)

def terminal(event):
    status=status_of(event)
    return status in TERMINAL or (status=="postponed" and event.get("replaced_by") is not None)

def resolve_current_season(league,today):
    seasons=core.items(core.api_get(f"leagues/{league['id']}/seasons/"))
    if not seasons: raise core.BzzoiroError(f"No seasons returned for {league.get('name')}")
    parsed=[]
    for season in seasons:
        try:
            start=date.fromisoformat(str(season.get("start_date"))[:10]) if season.get("start_date") else None
            end=date.fromisoformat(str(season.get("end_date"))[:10]) if season.get("end_date") else None
        except ValueError: start=end=None
        parsed.append((season,start,end))
    active=[x for x in parsed if x[1] and x[2] and x[1]<=today<=x[2]]
    if active: return max(active,key=lambda x:x[1])[0]
    upcoming=[x for x in parsed if x[1] and x[2] and x[1]>today]
    if upcoming: return min(upcoming,key=lambda x:x[1])[0]
    ended=[x for x in parsed if x[2] and x[2]<today]
    if ended: return max(ended,key=lambda x:x[2])[0]
    dated=[s for s,_,_ in parsed if str(s.get("year","")).isdigit()]
    if dated: return max(dated,key=lambda s:int(s["year"]))
    raise core.BzzoiroError(f"Cannot identify current season for {league.get('name')}")

def season_fa(season):
    try:
        a=date.fromisoformat(str(season["start_date"])[:10]); b=date.fromisoformat(str(season["end_date"])[:10])
        return persian_digits(f"{a.year}/{b.year}")
    except (KeyError,TypeError,ValueError):
        return persian_digits(str(season.get("name") or season.get("year") or "فصل جاری"))

def events_for_local_day(league,season,day):
    start=datetime.combine(day,time.min,tzinfo=LOCAL_TZ).astimezone(timezone.utc)
    end=(datetime.combine(day,time.min,tzinfo=LOCAL_TZ)+timedelta(days=1)-timedelta(microseconds=1)).astimezone(timezone.utc)
    rows=core.all_pages("events/",{"league_id":league["id"],"season_id":season["id"],
        "date_from":start.date().isoformat(),"date_to":end.date().isoformat(),"limit":200})
    return [e for e in rows if (dt:=event_datetime(e)) is not None and dt.date()==day
            and not (status_of(e)=="postponed" and e.get("replaced_by") is not None)]

def events_for_stage(league,season,stage):
    return core.all_pages("events/",{"league_id":league["id"],"season_id":season["id"],"stage":stage["stage"],"limit":200})

def send_if_changed(state,report,key,last_key,value_hash,metadata,posters,caption):
    existing=state["deliveries"].get(key)
    pending_keys=[k for k,v in state["deliveries"].items()
                  if v.get("status")=="pending" and (k==last_key or k.startswith(last_key+":"))]
    if (existing and existing.get("status")=="pending") or pending_keys:
        log(report,key,"pending","ارسال قبلی نامشخص مانده؛ برای جلوگیری از تکرار خودکار ارسال نشد.",pending_keys=pending_keys)
        return
    previous=state["last_sent"].get(last_key,{})
    if previous.get("fingerprint")==value_hash:
        if key not in state["deliveries"]: mark_unchanged(state,key,value_hash,metadata)
        log(report,key,"unchanged","داده نسبت به آخرین نسخه ارسالی تغییری نکرده است.")
        return
    if not reserve_delivery(state,key,value_hash,metadata):
        log(report,key,"skipped","این مورد قبلاً رزرو یا پردازش شده است.")
        return
    try:
        for poster in posters: send_photo(poster,caption,TOKEN,CHAT)
        finish_delivery(state,key,value_hash,last_key,{**metadata,"poster_count":len(posters)})
        log(report,key,"sent","پوستر با موفقیت ارسال شد.",poster_count=len(posters),fingerprint=value_hash)
    except Exception as exc:
        save_state(state); persist_state_to_github()
        log(report,key,"error",f"ارسال ناموفق/نامشخص: {type(exc).__name__}: {exc}")
        raise

def process_league_day(league,season,label,day,state,report):
    lid,sid,date_key=str(league["id"]),str(season["id"]),day.isoformat()
    prefix=f"table:{lid}:{sid}:{date_key}"
    if state.get("daily_checks",{}).get(prefix) == "complete":
        log(report,prefix,"skipped","بررسی جدول این رقابت برای این روز قبلاً تکمیل شده است.")
        return
    matches=events_for_local_day(league,season,day)
    if not matches:
        log(report,prefix,"not_due","برای این روز مسابقه‌ای ثبت نشده است."); return
    waiting=[e for e in matches if not terminal(e)]
    if waiting:
        counts={}
        for e in waiting:
            st=status_of(e); counts[st]=counts.get(st,0)+1
        log(report,prefix,"waiting",f"منتظر پایان {len(waiting)} مسابقه از {len(matches)} مسابقه.",statuses=counts); return
    if not any(status_of(e)=="finished" for e in matches):
        log(report,prefix,"not_due","مسابقه تمام‌شده‌ای برای به‌روزرسانی جدول وجود ندارد."); return
    standings=core.fetch_standings(league,season)
    groups=core.extract_rows(standings)
    if not groups: raise core.BzzoiroError(f"{label}: no recognizable standings rows")
    sfa,comp=season_fa(season),competition_fa(label)
    for index,(group,rows) in enumerate(groups,1):
        safe=re.sub(r"[^A-Za-z0-9_-]+","_",group).strip("_") or str(index)
        zones=core.zones_for_group(standings,group)
        value_hash=digest({"rows":rows,"zones":zones})
        gkey=group.lower(); delivery_key=f"{prefix}:{gkey}"
        if delivery_key in state["deliveries"]:
            rec=state["deliveries"][delivery_key]
            log(report,delivery_key,rec.get("status","skipped"),"این جدول برای این تاریخ قبلاً بررسی شده است."); continue
        group_fa="جدول کلی" if gkey=="overall" else (f"گروه {group[-1]}" if gkey.startswith("group ") else group)
        path=POSTERS/f"table_{lid}_{safe}_{date_key}.jpg"
        poster=render_standings(comp,sfa,group_fa,rows,path,zones=zones)
        caption=f"📊 جدول {comp} | {group_fa} | فصل {sfa}\n🧠⚽️ @Hooshball"
        send_if_changed(state,report,delivery_key,f"table:{lid}:{sid}:{gkey}",value_hash,
            {"type":"league_table","competition":label,"league_id":lid,"season_id":sid,
             "local_date":date_key,"group":group,"match_count":len(matches)},[poster],caption)
    state.setdefault("daily_checks",{})[prefix] = "complete"
    save_state(state)
    persist_state_to_github()
    log(report,prefix,"complete","بررسی روزانه همه گروه‌های جدول به پایان رسید.")

def process_stages(league,season,label,kind,state,report):
    comp,sfa=competition_fa(label),season_fa(season)
    for stage in core.stage_list(season):
        slug=stage.get("stage")
        if not slug or core.skip_stage(stage,kind,season): continue
        matches=events_for_stage(league,season,stage)
        key=f"stage:{league['id']}:{season['id']}:{slug}"
        if not matches:
            log(report,key,"not_due","برای این مرحله مسابقه‌ای ثبت نشده است."); continue
        waiting=[e for e in matches if not terminal(e)]
        if waiting:
            counts={}
            for e in waiting:
                st=status_of(e); counts[st]=counts.get(st,0)+1
            log(report,key,"waiting",f"مرحله کامل نشده؛ {len(waiting)} مسابقه باقی مانده.",statuses=counts); continue
        if not any(status_of(e)=="finished" for e in matches):
            log(report,key,"not_due","مسابقه تمام‌شده‌ای برای انتشار وجود ندارد."); continue
        fields=("id","status","event_date","home_team_id","away_team_id","home_team_name","away_team_name",
                "home_score","away_score","extra_time_score","penalty_shootout","previous_leg_event_id","replaced_by")
        stable=[{k:e.get(k) for k in fields} for e in matches]
        value_hash=digest(sorted(stable,key=lambda x:str(x.get("id"))))
        if state["last_sent"].get(key,{}).get("fingerprint")==value_hash:
            log(report,key,"unchanged","نتایج مرحله نسبت به آخرین نسخه ارسالی تغییری نکرده است."); continue
        if not state.get("bootstrap_completed") and key not in state["last_sent"]:
            played_times=[event_datetime(event) for event in matches]
            latest=max((item for item in played_times if item is not None),default=None)
            grace_hours=int(os.getenv("BACKFILL_GRACE_HOURS","36"))
            if latest is None or datetime.now(LOCAL_TZ)-latest > timedelta(hours=grace_hours):
                state["last_sent"][key]={"fingerprint":value_hash,"baseline_at":datetime.now(LOCAL_TZ).isoformat()}
                save_state(state); persist_state_to_github()
                log(report,key,"baseline","مرحله پیش از فعال‌سازی ربات تمام شده؛ برای جلوگیری از ارسال انبوه، فقط به‌عنوان مبنا ثبت شد.",event_count=len(matches))
                continue
        # Fetch detailed first-leg data only when a completed round actually needs a new poster.
        matches=core.enrich_knockout_events(league,stage,matches)
        for event in matches:
            event["_round_fa"]=stage_fa(str(stage.get("stage_name") or slug),str(event.get("round_label") or ""))
        translated=stage_fa(str(stage.get("stage_name") or slug))
        safe=re.sub(r"[^A-Za-z0-9_-]+","_",str(slug)).strip("_") or "stage"
        posters=render_stage(comp,sfa,translated,matches,POSTERS/f"stage_{league['id']}_{safe}.jpg")
        caption=f"🏆 {comp} | مرحله: {translated} | فصل {sfa}\n🧠⚽️ @Hooshball"
        send_if_changed(state,report,f"{key}:v{value_hash[:12]}",key,value_hash,
            {"type":"knockout_stage","competition":label,"league_id":str(league["id"]),
             "season_id":season["id"],"stage":slug,"stage_name":stage.get("stage_name"),
             "match_count":len(matches)},posters,caption)

def discover():
    found=[]
    for spec in core.DOMESTIC:
        rows=core.all_pages("leagues/",{"country":spec["country"],"limit":200})
        league=core.match_league(rows,spec["league"])
        if league: found.append((f"{spec['country']} top division",league,"domestic-league"))
        else: print(f"[WARN] {spec['country']} top division not found")
        for cup,aliases in spec["cups"]:
            item=core.match_league(rows,aliases)
            if item: found.append((f"{spec['country']} {cup}",item,"domestic-cup"))
            else: print(f"[WARN] {spec['country']} {cup} not found")
    all_leagues=core.all_pages("leagues/",{"limit":200})
    for spec in core.UEFA:
        league=core.match_league(all_leagues,spec["aliases"])
        if league: found.append((spec["name"],league,"uefa"))
        else: print(f"[WARN] {spec['name']} not found")
    return found

def main():
    missing=[k for k,v in (("BZZOIRO_API_KEY",os.getenv("BZZOIRO_API_KEY","").strip()),
                           ("TELEGRAM_BOT_TOKEN",TOKEN),("TELEGRAM_CHAT_ID",CHAT)) if not v]
    if missing: raise core.BzzoiroError("Missing environment variables: "+", ".join(missing))
    ARTIFACTS.mkdir(exist_ok=True); POSTERS.mkdir(parents=True,exist_ok=True)
    state=load_state(); now=datetime.now(LOCAL_TZ); today=now.date()
    days=(today-timedelta(days=1),today)
    report={"run_at":now.isoformat(),"timezone":TZ_NAME,"checked_local_dates":[d.isoformat() for d in days],
            "activity":[],"errors":[]}
    for label,league,kind in discover():
        try:
            season=resolve_current_season(league,today)
            log(report,f"competition:{league['id']}","discovered",
                f"{label}; season={season.get('name')}; season_id={season.get('id')}",kind=kind)
            if kind in {"domestic-league","uefa"}:
                for day in days: process_league_day(league,season,label,day,state,report)
            if kind in {"domestic-cup","uefa"}:
                process_stages(league,season,label,kind,state,report)
        except Exception as exc:
            message=f"{label}: {type(exc).__name__}: {exc}"
            report["errors"].append(message); log(report,f"competition:{league.get('id')}","error",message)
    state["bootstrap_completed"] = True
    save_state(state); persist_state_to_github()
    (ARTIFACTS/"production_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    lines=["# Bzzoiro production run","",f"- Run: {report['run_at']}",f"- Timezone: {TZ_NAME}",
           f"- Checked local dates: {', '.join(report['checked_local_dates'])}","","## Delivery log"]
    lines += [f"- [{x['status'].upper()}] {x['key']} — {x['message']}" for x in report["activity"]]
    if report["errors"]: lines += ["","## Errors"]+[f"- {e}" for e in report["errors"]]
    else: lines += ["","No competition-level errors."]
    (ARTIFACTS/"production_report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print((ARTIFACTS/"production_report.md").read_text(encoding="utf-8"))
    return 1 if report["errors"] else 0

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}",file=sys.stderr); sys.exit(1)
