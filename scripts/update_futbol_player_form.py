"""Refresh a bounded player snapshot from verified PitchAPI finals."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import time
from threading import Lock
from zoneinfo import ZoneInfo
from probe_futbol_pitchapi import APIError, http_api, ident, norm
from probe_futbol_players import PHOTO, entries, find, goalkeeper_evidence, index, key, num, numeric, verified_shots

SIDES=("home","away")
def stamp(s):
    try:
        d=datetime.fromisoformat(s)
        return d if d.tzinfo is not None else None
    except (ValueError,TypeError):return None

def measure(raw,lo,hi):
    return num(raw) if numeric(raw,lo,hi) else None

def row_players(get,task):
    code,mid,row=task
    payload={};errors=Counter()
    for name in ("players","advanced/players","shots"):
        try:payload[name]=get("/matches/"+mid+"/"+name)
        except APIError as exc:errors[name+" "+str(exc)]+=1
    base=index(payload.get("players"),{row["home"],row["away"]})
    adv=payload.get("advanced/players")
    advanced=index(adv.get("players"),{row["home"],row["away"]}) if isinstance(adv,dict) and adv.get("match_id")==mid else {}
    if not base or any(sum(x["team_id"]==row[s] for x in base.values())<11 for s in SIDES):
        return code,mid,None,errors
    shots=verified_shots(payload.get("shots"),mid,row,base)
    by_player={}
    if shots is not None:
        for shot in shots:
            pid=shot["player"]["id"]
            record=by_player.setdefault(pid,{"shots":0,"on_target":0,"xg":0.})
            record["shots"]+=1
            record["on_target"]+=int(key(shot.get("event_type")) in {"goal","attemptsaved"} and not shot.get("is_blocked") and not shot.get("is_saved_off_line"))
            record["xg"]+=num(shot["expected_goals"])
    eligible={};keep=set();basis={}
    for pid,info in base.items():
        identity=info["player"]
        a=advanced.get(pid,{})
        if a.get("team_id")!=info["team_id"] or norm(a.get("player",{}).get("name"))!=norm(identity["name"]):a={}
        items=list(entries(info.get("stats",{})))
        minutes=find(items,"minutes",0,102)
        if minutes is None:minutes=measure(a.get("minutes_played"),0,102)
        if minutes is None or minutes<=0:continue
        # A verified keeper object identifies the role; an explicit saves field also identifies a substitute keeper.
        save=find(items,"saves",0,50)
        is_keeper=isinstance(a.get("goalkeeping"),dict) or save is not None
        if is_keeper:keep.add(pid)
        image=identity.get("image_url")
        xag=(a.get("creation") or {}).get("xag")
        passes=(a.get("passing") or {}).get("key_passes")
        metrics={"goals":find(items,"goals",0,20),"assists":find(items,"assists",0,20),
                 "xag":measure(xag,0,20),"passes":measure(passes,0,100)}
        if shots is not None:
            metrics.update(by_player.get(pid,{"shots":0,"on_target":0,"xg":0.}))
        basis[pid]={"team":info["team_id"],"minutes":minutes,"saves":save,
                    "faced":find(items,"faced",0,50),"conceded":find(items,"conceded",0,25),
                    "prevented":find(items,"prevented",-25,25)}
        eligible[pid]={"name":identity["name"],"team":info["team_id"],"minutes":minutes,"keeper":is_keeper,
                      "position":identity.get("position_id") if type(identity.get("position_id")) is int else None,
                      "photo":image if isinstance(image,str) and PHOTO.fullmatch(image) else None,
                      "metrics":{k:round(v,3) for k,v in metrics.items() if v is not None}}
    proof=goalkeeper_evidence(shots,keep,basis,row) if shots is not None else {}
    for pid in keep:
        k=basis[pid]; out=eligible[pid]["metrics"]
        shot=proof.get(pid)
        if k["saves"] is not None:out["saves"]=k["saves"]
        direct=k["faced"] is not None and k["saves"] is not None and k["conceded"] is not None and k["faced"]==k["saves"]+k["conceded"]
        if direct:out["faced"]=k["faced"];out["paired_saves"]=k["saves"]
        elif shot:
            out["faced"],out["paired_saves"]=shot[:2]
            out.setdefault("saves",shot[1])
        # Prefer the provider's explicit measure; do not extrapolate it.
        if k["prevented"] is not None:out["prevented"]=k["prevented"]
    return code,mid,({"start":row["start"],"home":row["home"],"away":row["away"],"players":eligible} if eligible else None),errors

CARACAS=ZoneInfo("America/Caracas")
HORIZON=7
MAX_FETCH=480
RETAIN_DAYS=45

def select(history,context,now):
    fixtures={}; priorities={}; eligible=Counter(); missing=Counter()
    for code, group in history["competitions"].items():
        club_games={}
        for mid,row in sorted(group["events"].items(),key=lambda x:(x[1]["start"],x[0]),reverse=True):
            start=stamp(row.get("start"))
            if not ident(mid,"m") or not start or start>=now:continue
            for side in SIDES:
                club_games.setdefault(row[side],[]).append((mid,row))
        fixtures[code]={}
        for g in sorted(context.get("competitions",{}).get(code,{}).get("games",[]),key=lambda x:x.get("start") or ""):
            start=stamp(g.get("start"))
            if g.get("complete") or g.get("dateTBD") or g.get("state")!="pre" or not start or not now<start<=now+timedelta(days=HORIZON):continue
            eligible[code]+=1
            teams=[group["teams"].get(g[s]["id"]) for s in SIDES]
            if not all(ident(t,"t") for t in teams) or teams[0]==teams[1]:
                missing[code]+=1;continue
            fixtures[code][g["id"]]={}
            for side,club in zip(SIDES,teams):
                for depth in (5,10):
                    fixtures[code][g["id"]].setdefault(side,{})[str(depth)]=[
                        mid for mid,_ in club_games.get(club,[])[:depth]]
                for rank,(mid,row) in enumerate(club_games.get(club,[])[:10]):
                    if row.get("status")!="verified":continue
                    key_=(code,mid)
                    # Cover both teams' last five for earlier kickoffs before adding older rows.
                    priority=(rank>=5,start,rank,code,mid)
                    if key_ not in priorities or priority<priorities[key_][0]:
                        priorities[key_]=(priority,(code,mid,row))
    for code in context.get("competitions",{}).keys()-history["competitions"].keys():
        for g in context["competitions"][code].get("games",[]):
            start=stamp(g.get("start"))
            if not g.get("complete") and not g.get("dateTBD") and g.get("state")=="pre" and start and now<start<=now+timedelta(days=HORIZON):
                eligible[code]+=1;missing[code]+=1
    return [task for _,task in sorted(priorities.values())],fixtures,eligible,missing

METRICS={"goals":(0,20),"assists":(0,20),"xag":(0,20),"passes":(0,100),
         "shots":(0,70),"on_target":(0,50),"xg":(0,30),"saves":(0,50),
         "faced":(0,50),"paired_saves":(0,50),"prevented":(-25,25)}

def valid_row(mid,row,source,now):
    if not ident(mid,"m") or not isinstance(row,dict) or not isinstance(source,dict) or source.get("status")!="verified":return False
    if not all(row.get(k)==source.get(k) for k in ("start","home","away")):return False
    start=stamp(row.get("start"))
    if not start or start>=now or row["home"]==row["away"] or not all(ident(row[s],"t") for s in SIDES):return False
    if "retrieved_at" in row:
        seen=stamp(row["retrieved_at"])
        if not seen or not start<=seen<=now or type(row.get("complete")) is not bool:return False
    players=row.get("players")
    if not isinstance(players,dict) or not 1<=len(players)<=100:return False
    counts=Counter()
    for pid,p in players.items():
        if not ident(pid,"p") or not isinstance(p,dict) or p.get("team") not in (row["home"],row["away"]):return False
        if not isinstance(p.get("name"),str) or not p["name"].strip() or len(p["name"])>160 or type(p.get("keeper")) is not bool:return False
        if type(p.get("minutes")) not in (int,float) or not numeric(p["minutes"],1,102):return False
        photo=p.get("photo")
        if photo is not None and (not isinstance(photo,str) or not PHOTO.fullmatch(photo)):return False
        vals=p.get("metrics")
        if not isinstance(vals,dict) or any(k not in METRICS or type(v) not in (int,float) or not numeric(v,*METRICS[k]) for k,v in vals.items()):return False
        if "paired_saves" in vals and ("faced" not in vals or vals["paired_saves"]>vals["faced"]):return False
        counts[p["team"]]+=1
    return min(counts[row[s]] for s in SIDES)>=11

def hydrate(previous,history,wanted,now):
    pre=previous.get("competitions",{}) if previous and previous.get("schema_version")==1 and previous.get("source")=="PitchAPI" else {}
    result={}
    for code,g in history["competitions"].items():
        old=pre.get(code,{})
        events={}
        if (old.get("season"),old.get("league_id"))==(g["season"],g["league_id"]):
            for mid,row in old.get("events",{}).items():
                if valid_row(mid,row,g["events"].get(mid),now) and ((code,mid) in wanted or stamp(row["start"])>=now-timedelta(days=RETAIN_DAYS)):
                    events[mid]=row
        result[code]={"season":g["season"],"league_id":g["league_id"],"events":events}
    return result

def richness(row):
    return sum(1+len(p["metrics"]) for p in row["players"].values())

# Freshness is an age, not a calendar day: inputs refreshed minutes before
# Caracas midnight are still usable after it, and same-day inputs can be too
# old. 36 hours covers one missed daily producer cycle (context/history run
# once a day) for every scheduled capture slot, without presenting older
# inputs as current.
MAX_INPUT_AGE=timedelta(hours=36)

def input_stamps(history,context):
    return stamp(context.get("updated_at")),stamp(history.get("updated_at"))

def sources_fresh(history,context,now):
    context_at,history_at=input_stamps(history,context)
    if not context_at or not history_at:
        return False
    try:
        context_day=datetime.strptime(context.get("date"),"%Y-%m-%d").date()
    except (TypeError,ValueError):
        return False
    # context.date is the Caracas day its collection started; it may lag
    # updated_at by one day if collection crossed midnight, never more.
    collected=context_at.astimezone(CARACAS).date()
    if not collected-timedelta(days=1)<=context_day<=collected:
        return False
    return all(t<=now and now-t<=MAX_INPUT_AGE for t in (context_at,history_at))

def require_fresh_sources(history,context,now):
    """Fail visibly instead of ending green without a capture."""
    if sources_fresh(history,context,now):
        return
    raise SystemExit(
        "No se captura la forma de jugadores: calendario o historial demasiado "
        f"viejos o sin fecha válida (contexto: {context.get('updated_at')!r}, "
        f"historial: {history.get('updated_at')!r}; máximo "
        f"{MAX_INPUT_AGE.total_seconds()/3600:.0f} h). Se conserva la última "
        "captura; actualiza primero el contexto y el historial de fútbol.")

def capture_is_current(previous,history,context,now):
    """True when the previous capture already used the newest inputs.

    The date does not matter: if either input was refreshed after the
    previous capture, a new capture is due even on the same Caracas day.
    """
    if not previous:
        return False
    last=stamp(previous.get("updated_at"))
    stamps=input_stamps(history,context)
    return bool(last and all(stamps) and last<=now and last>=max(stamps))

def fixture_counts(fixtures,groups):
    return {c:{gid:{side:sum(mid in groups[c]["events"] for mid in parts["5"]) for side,parts in window.items()}
               for gid,window in games.items()} for c,games in fixtures.items()}

def check_snapshot(snap,history,context,now):
    as_of=stamp(snap.get("selection_as_of")); updated=stamp(snap.get("updated_at"))
    assert snap.get("schema_version")==1 and snap.get("source")=="PitchAPI" and as_of and updated and as_of<=updated<=now, "Fecha o fuente no válida"
    _,fixtures,eligible,missing=select(history,context,as_of)
    assert set(snap["competitions"])==set(history["competitions"]), "Competiciones distintas"
    for code,g in history["competitions"].items():
        b=snap["competitions"][code]
        assert (b["season"],b["league_id"])==(g["season"],g["league_id"])
        assert all(valid_row(mid,row,g["events"].get(mid),updated) for mid,row in b["events"].items()), "Fichas no verificadas"
    counts=fixture_counts(fixtures,snap["competitions"])
    coverage={c:{"upcoming":eligible[c],"without_match":missing[c],"with_three":sum(min(n.values())>=3 for n in counts.get(c,{}).values())} for c in sorted(eligible)}
    assert snap["test_fixtures"]==counts and snap["coverage"]==coverage, "Cobertura inconsistente"
    assert any(g["with_three"] for g in coverage.values()), "Ningún cruce dispone de tres fichas por equipo"
    return coverage

def summarize(message):
    print(message)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a",encoding="utf-8") as stream:stream.write(message+"\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--previous",type=Path)
    parser.add_argument("--output",type=Path,default=Path("build/futbol/player-form.json"))
    parser.add_argument("--verify",type=Path)
    parser.add_argument("--daily",action="store_true")
    parser.add_argument("--cache-only",action="store_true")
    opts=parser.parse_args()
    history=json.loads(Path("data/futbol/history.json").read_text())
    context=json.loads(Path("data/futbol/context.json").read_text())
    assert history.get("source")=="PitchAPI" and history.get("schema_version")==1 and context.get("source")=="ESPN"
    now=datetime.now(timezone.utc)
    if opts.verify:
        check_snapshot(json.loads(opts.verify.read_text()),history,context,now)
        summarize("Captura de jugadores verificada.");return
    previous=json.loads(opts.previous.read_text()) if opts.previous and opts.previous.is_file() else None
    if opts.daily:
        try:
            require_fresh_sources(history,context,now)
        except SystemExit as exc:
            summarize(str(exc));raise
        if capture_is_current(previous,history,context,now):
            summarize("La captura de jugadores ya usa el calendario e historial más recientes; no se consulta PitchAPI otra vez.");return
    tasks,fixtures,eligible,missing=select(history,context,now)
    if not tasks:
        summarize("Sin cruces próximos con historial verificable; no se reemplaza la captura.");return
    groups=hydrate(previous,history,{(c,m) for c,m,_ in tasks},now)
    todo=[]
    for code,mid,row in tasks:
        current=groups[code]["events"].get(mid)
        tried=stamp(current.get("retrieved_at")) if current else None
        if not current or (current.get("complete") is False and tried and tried<=now-timedelta(days=2)):
            todo.append((code,mid,row))
    chosen=[] if opts.cache_only else todo[:MAX_FETCH]
    errors=Counter(); kept=0; requested=0
    if chosen:
        key_value=os.environ.get("PITCHAPI_KEY")
        if not key_value:raise SystemExit("Falta el secreto de PitchAPI.")
        raw=http_api(key_value,max_calls=3*len(chosen));lock=Lock();next_call=0.;blocked=False
        def get(path):
            nonlocal next_call,requested,blocked
            with lock:
                if blocked:raise APIError("Proveedor detenido para conservar la cuota")
                delay=next_call-time.monotonic()
                if delay>0:time.sleep(delay)
                next_call=time.monotonic()+0.20
                requested+=1
            try:return raw(path)
            except APIError as error:
                if str(error) in {"HTTP 401","HTTP 403","HTTP 429"}:
                    with lock:blocked=True
                raise
        by_id={(c,m):row for c,m,row in chosen}
        with ThreadPoolExecutor(max_workers=6) as pool:
            for code,mid,row,issue in pool.map(lambda t:row_players(get,t),chosen):
                errors.update(issue)
                if not row:continue
                retrieved=datetime.now(timezone.utc)
                row["retrieved_at"]=retrieved.isoformat();row["complete"]=not bool(issue)
                if not valid_row(mid,row,by_id[(code,mid)],retrieved):continue
                old=groups[code]["events"].get(mid)
                if old and richness(row)<richness(old):continue
                groups[code]["events"][mid]=row;kept+=1
        if blocked or (not kept and any(mid not in groups[code]["events"] for code,mid,_ in chosen)):
            raise SystemExit("No se publica: PitchAPI no permitió completar la descarga. La captura anterior queda intacta.")
    counts=fixture_counts(fixtures,groups)
    coverage={c:{"upcoming":eligible[c],"without_match":missing[c],"with_three":sum(min(n.values())>=3 for n in counts.get(c,{}).values())} for c in sorted(eligible)}
    result={"schema_version":1,"source":"PitchAPI","updated_at":datetime.now(timezone.utc).isoformat(),
        "selection_as_of":now.isoformat(),"competitions":groups,"test_fixtures":counts,"coverage":coverage}
    check_snapshot(result,history,context,datetime.now(timezone.utc))
    total=sum(len(g["events"]) for g in groups.values())
    summarize(f"Cruces con al menos tres fichas por equipo: {sum(x['with_three'] for x in coverage.values())}/{sum(eligible.values())}. "
              f"Históricos verificados: {total}. Consultas nuevas: {requested}. Fichas descargadas o mejoradas: {kept}. "
              f"Pendientes de descarga: {max(0,len(todo)-kept)}. Incidencias en las consultas: {sum(errors.values())}.")
    opts.output.parent.mkdir(parents=True,exist_ok=True)
    temp=opts.output.with_suffix(".tmp")
    temp.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":"))+"\n",encoding="utf-8")
    temp.replace(opts.output)

if __name__=="__main__":main()
