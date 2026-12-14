from __future__ import annotations
import json, os, subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
STATE_PATH = Path(os.getenv("STATE_PATH", "state.json"))
def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists(): return {"version":1,"last_sent":{},"deliveries":{},"daily_checks":{},"bootstrap_completed":False}
    data=json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if not isinstance(data,dict): raise RuntimeError("Delivery state must be a JSON object")
    data.setdefault("version",1); data.setdefault("last_sent",{}); data.setdefault("deliveries",{}); data.setdefault("daily_checks",{}); data.setdefault("bootstrap_completed",False)
    return data
def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.write_text(json.dumps(state,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
def persist_state_to_github() -> None:
    if os.getenv("GITHUB_ACTIONS","").lower() != "true": return
    def run(args,check=True): return subprocess.run(args,check=check,text=True,capture_output=True)
    run(["git","config","user.name","github-actions[bot]"])
    run(["git","config","user.email","41898282+github-actions[bot]@users.noreply.github.com"])
    run(["git","add",str(STATE_PATH)])
    diff=run(["git","diff","--cached","--quiet"],check=False)
    if diff.returncode == 0: return
    if diff.returncode != 1: raise RuntimeError(f"Unable to inspect staged state: {diff.stderr}")
    stamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    run(["git","commit","-m",f"chore: persist delivery state ({stamp})"])
    run(["git","push","origin",os.getenv("GITHUB_REF_NAME","main")])
def reserve_delivery(state,key,digest,metadata):
    current=state["deliveries"].get(key)
    if current and current.get("status") in {"pending","sent","unchanged"}: return False
    state["deliveries"][key]={**metadata,"fingerprint":digest,"status":"pending","reserved_at":datetime.now(timezone.utc).isoformat()}
    save_state(state); persist_state_to_github(); return True
def finish_delivery(state,key,digest,last_sent_key=None,metadata=None):
    record=state["deliveries"][key]; record.update(metadata or {})
    record.update({"status":"sent","sent_at":datetime.now(timezone.utc).isoformat(),"fingerprint":digest})
    if last_sent_key: state["last_sent"][last_sent_key]={"fingerprint":digest,"sent_at":record["sent_at"]}
    save_state(state); persist_state_to_github()
def mark_unchanged(state,key,digest,metadata):
    state["deliveries"][key]={**metadata,"fingerprint":digest,"status":"unchanged","checked_at":datetime.now(timezone.utc).isoformat()}
    save_state(state); persist_state_to_github()
