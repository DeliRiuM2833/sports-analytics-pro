"""Read official NBA availability by matchup and publication time."""
import re
import subprocess
from datetime import datetime, timedelta
from html import unescape
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from nba_context import instant

INDEX = "https://www.nba.com/players/injury-report"
CDN = "https://ak-static.cms.nba.com/referee/injury/"
FILE = re.compile(r"https://ak-static\.cms\.nba\.com/referee/injury/Injury-Report_(\d{4}-\d\d-\d\d_\d\d_\d\d[AP]M)\.pdf")
ET = ZoneInfo("America/New_York")
DATE = re.compile(r"^\d{2}/\d{2}/\d{4}\b")
PAIR = re.compile(r"\b[A-Z]{2,4}@[A-Z]{2,4}\b")
TIP = re.compile(r"^\d\d:\d\d\s*\(ET\)")
STATUS = re.compile(r"\s{2,}(Out|Doubtful|Questionable|Probable|Available)(?=\s{2,}|$)", re.I)
CODES = {"GS":"GSW", "NY":"NYK", "NO":"NOP", "SA":"SAS", "UTAH":"UTA", "WSH":"WAS", "BKN":"BKN"}
TEAM_NAMES = dict(zip(
    "ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split(),
    ("Atlanta Hawks", "Boston Celtics", "Brooklyn Nets", "Charlotte Hornets", "Chicago Bulls",
     "Cleveland Cavaliers", "Dallas Mavericks", "Denver Nuggets", "Detroit Pistons", "Golden State Warriors",
     "Houston Rockets", "Indiana Pacers", "LA Clippers", "Los Angeles Lakers", "Memphis Grizzlies",
     "Miami Heat", "Milwaukee Bucks", "Minnesota Timberwolves", "New Orleans Pelicans",
     "New York Knicks", "Oklahoma City Thunder", "Orlando Magic", "Philadelphia 76ers",
     "Phoenix Suns", "Portland Trail Blazers", "Sacramento Kings", "San Antonio Spurs",
     "Toronto Raptors", "Utah Jazz", "Washington Wizards")))
ALIASES = sorted([(name,key) for key,name in TEAM_NAMES.items()] + [("Los Angeles Clippers","LAC")],
                 key=lambda x:-len(x[0]))


def code(symbol):
    return CODES.get(symbol, symbol)


def game_key(game):
    day = instant(game["startTimeUTC"]).astimezone(ET).date()
    return day.isoformat(), *(code(game[k]["abbrev"]) for k in ("awayTeam", "homeTeam"))


def read_url(url, limit):
    for attempt in range(2):
        try:
            return download(url,limit)
        except OSError as error:
            if attempt or isinstance(error,HTTPError) and error.code < 500:
                raise


def download(url, limit):
    allowed = "www.nba.com" if url == INDEX else "ak-static.cms.nba.com"
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"})
    with urlopen(req,timeout=15) as result:
        from urllib.parse import urlsplit
        dest=urlsplit(result.geturl())
        if dest.scheme != "https" or dest.hostname != allowed:
            raise ValueError("Fuente NBA redirigida fuera de su dominio")
        body = result.read(limit+1)
    if len(body)>limit:
        raise ValueError("Documento oficial demasiado grande")
    return body


def listing(body):
    entries = {}
    for m in FILE.finditer(unescape(body.decode("utf-8", errors="replace"))):
        at=datetime.strptime(m[1],"%Y-%m-%d_%I_%M%p").replace(tzinfo=ET)
        entries[at]=m[0]
    return sorted(entries.items(),reverse=True)


def pdf_text(pdf):
    if not pdf.startswith(b"%PDF-"):
        raise ValueError("El documento oficial no es PDF")
    return subprocess.run(["pdftotext","-layout","-","-"],input=pdf,check=True,
                          capture_output=True,timeout=8).stdout.decode("utf-8")


def parse(text, published):
    header=re.search(r"Injury Report:\s*(\d\d/\d\d/\d\d \d\d:\d\d [AP]M)",text)
    if not header or datetime.strptime(header[1],"%m/%d/%y %I:%M %p") != published.astimezone(ET).replace(tzinfo=None):
        raise ValueError("Hora de reporte oficial inconsistente")
    day=key=team=None
    rows={}
    for raw in text.splitlines():
        line=raw.strip()
        if not line or line.startswith(("Game Date","Injury Report:","Page ")):
            continue
        d=DATE.match(line)
        if d:
            day=datetime.strptime(d[0],"%m/%d/%Y").date().isoformat()
            key=team=None
            line=line[d.end():].strip()
        t=TIP.match(line)
        if t: line=line[t.end():].strip()
        m=PAIR.match(line)
        if m:
            away,home=map(code,m[0].split("@"))
            key=(day,away,home)
            team=None
            line=line[m.end():].strip()
        if key is None: continue
        for name,abbrev in ALIASES:
            if line==name or line.startswith(name+"  "):
                team=abbrev if abbrev in key[1:] else None
                line=line[len(name):].strip()
                if team:
                    rows.setdefault(key,{}).setdefault(team,{"state":"unknown","players":[]})
                break
        if team is None: continue
        entry=rows[key][team]
        if line.strip().upper()=="NOT YET SUBMITTED":
            entry.update(state="not_submitted",players=[])
        elif line.strip().upper()=="NONE":
            entry.update(state="clear",players=[])
        else:
            st=STATUS.search(line)
            if not st: continue
            player=line[:st.start()].strip()
            if "," not in player or len(player)>90:
                continue
            status=st[1].title()
            entry["state"]="reported"
            if not any(p["player"]==player for p in entry["players"]):
                entry["players"].append({"player":player,"status":status})
    return rows


def enrich(document, now, fetch=read_url, decode=pdf_text):
    src=document["sources"]["official_injuries"]
    src.update(url=INDEX,updated_at=now.isoformat(),covered_teams=0,total_teams=2*len(document["games"]))
    if not document["games"]:
        src.update(status="ok")
        return
    try:
        entries=listing(fetch(INDEX,3_000_000))
        if not entries: raise ValueError("Índice oficial no contiene reportes PDF")
    except (OSError,ValueError):
        src.update(status="error")
        document["warnings"].append("No se pudo consultar el índice oficial NBA")
        return
    cache={}
    for g in document["games"]:
        if g["status"] in {"postponed","cancelled"} or not g.get("time_valid",True):
            continue
        tip=instant(g["startTimeUTC"]);limit=min(now,tip);key=game_key(g)
        # Always select the closest verified PDF before tipoff. Explicit non-submission
        # in that PDF must not be replaced by an older status.
        candidates=[(at,url) for at,url in entries if limit-timedelta(hours=36)<=at<=now and at<tip][:3]
        for at,url in candidates:
            if url not in cache:
                try:
                    cache[url]=parse(decode(fetch(url,2_000_000)),at)
                except (OSError,ValueError,subprocess.SubprocessError):
                    cache[url]={}
            found=cache[url].get(key)
            if not found: continue
            for side,abb in zip(("away","home"),key[1:]):
                team=found.get(abb,{"state":"unknown","players":[]})
                document["contexts"][g["id"]][side]["official_availability"]={
                    **team,"published_at":at.isoformat(),"url":url}
                if team["state"] in {"reported","clear"}:
                    src["covered_teams"]+=1
            break
    src["status"]="ok" if src["covered_teams"]==src["total_teams"] else "partial"
