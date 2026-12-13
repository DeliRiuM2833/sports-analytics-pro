"""Pregame NBA starting fives; two matching explicit publications, never projections."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import json
import re
import unicodedata
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from nba_context import instant

ET=ZoneInfo("America/New_York")
SIDES=("away","home")
NBA="NBA"
ESPN="ESPN"
ROTO="RotoWire"
PROVIDERS=(NBA,ESPN,ROTO)
ROTO_URL="https://www.rotowire.com/basketball/nba-lineups.php"
NBA_GAMES="https://www.nba.com/games?date="
NBA_BOX="https://cdn.nba.com/static/json/liveData/boxscore/boxscore_"
ESPN_URL="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event="
ALIASES={"GS":"GSW","NO":"NOP","NY":"NYK","SA":"SAS","UTAH":"UTA","WSH":"WAS","BRK":"BKN","PHO":"PHX"}

def now_utc():return datetime.now(timezone.utc)
def abbr(s):return ALIASES.get(str(s).upper(),str(s).upper())
def key(name):
    if not isinstance(name,str):return ""
    return "".join(c for c in unicodedata.normalize("NFKD",name.casefold()) if c.isalnum())
def lineup(names):
    if len(names)==5 and all(isinstance(n,str) and 2<=len(n.split()) and len(n)<=96 and key(n) for n in names):
        if len(set(map(key,names)))==5:return names
    return []
def resolve(sources, out=()):
    explicit={}; projected={}; groups=defaultdict(list)
    for src,row in sources.items():
        names=lineup(row.get("players",[]))
        if not names:continue
        if row["state"]=="explicit":
            explicit[src]=names;groups[tuple(sorted(map(key,names)))].append(src)
        if row["state"]=="projected":projected[src]=names
    excluded=set(map(key,out))
    votes=max(groups.values(),key=len,default=[])
    if len(votes)>=2 and not (excluded & set(map(key,explicit[votes[0]]))):
        return dict(state="confirmed",players=explicit[votes[0]],agreement=votes)
    if len(groups)>1 or any(excluded & set(map(key,n)) for n in explicit.values()):
        return dict(state="disputed",players=[],agreement=[])
    if explicit:
        return dict(state="one_source",players=next(iter(explicit.values())),agreement=votes)
    names=next((n for n in projected.values() if not (excluded & set(map(key,n)))),[])
    return dict(state="projected" if names else "pending",players=names,agreement=[])

def fetch(url):
    with urlopen(Request(url,headers={"Accept":"application/json,text/html","User-Agent":"SportsAnalyticsPro/1.0"}),timeout=12) as response:
        return response.read(5_000_001).decode("utf-8")
def next_data(html):
    m=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',html,re.S)
    if not m:raise ValueError("Formato NBA no disponible")
    return json.loads(m[1])["props"]["pageProps"]
def nba_schedule(html,day):
    d=next_data(html)
    if d.get("selectedDate")!=day or d.get("hasError"):raise ValueError("Fecha NBA sin verificar")
    return [c["cardData"] for m in d["gameCardFeed"]["modules"] for c in m.get("cards",[])
            if c.get("cardData",{}).get("gameId")]
def nba_match(rows,g):
    t=instant(g["startTimeUTC"])
    matches=[r for r in rows if all(abbr(r[s+"Team"]["teamTricode"])==abbr(g[s+"Team"]["abbrev"]) for s in SIDES)
             and instant(r["gameTimeUtc"])==t]
    if len(matches)!=1 or not re.fullmatch(r"\d{10}",str(matches[0]["gameId"])):raise ValueError("Identidad NBA sin verificar")
    return matches[0]

def parse_nba(doc,match,g):
    d=doc["game"]
    if str(d["gameId"])!=str(match["gameId"]) or any(abbr(d[s+"Team"]["teamTricode"])!=abbr(g[s+"Team"]["abbrev"]) for s in SIDES):
        raise ValueError("Partido o equipos NBA distintos")
    if d.get("gameTimeUTC") and instant(d["gameTimeUTC"])!=instant(g["startTimeUTC"]):raise ValueError("Hora NBA distinta")
    if d.get("gameStatus")!=1 or d.get("period") not in (0,None):return {},False
    return {s:lineup([p.get("name") or f'{p.get("firstName","")} {p.get("familyName","")}'.strip()
                      for p in d[s+"Team"].get("players",[]) if p.get("starter") in (True,"1")])
            for s in SIDES},True

def parse_espn(doc,g):
    c=doc["header"]["competitions"]
    if len(c)!=1 or str(c[0]["id"])!=g["id"] or instant(c[0]["date"])!=instant(g["startTimeUTC"]):
        raise ValueError("Partido ESPN distinto")
    c=c[0]
    if {x["homeAway"]:str(x["id"]) for x in c["competitors"]}!={s:g[s+"Team"]["id"] for s in SIDES}:
        raise ValueError("Equipos ESPN distintos")
    status=c.get("status",{}).get("type",{})
    if status.get("state")!="pre" or status.get("name") not in {"STATUS_SCHEDULED","STATUS_PREGAME"}:return {},False
    result={}
    for s in SIDES:
        rows=[p for p in doc.get("boxscore",{}).get("players",[]) if str(p.get("team",{}).get("id"))==g[s+"Team"]["id"]]
        if len(rows)!=1:continue
        groups=rows[0].get("statistics",[])
        usable=[lineup([p.get("athlete",{}).get("displayName") for p in group.get("athletes",[])
                        if p.get("starter") is True and p.get("didNotPlay") is not True]) for group in groups]
        usable=[n for n in usable if n]
        if usable and len({tuple(sorted(map(key,n))) for n in usable})==1:result[s]=usable[0]
    return result,True

class Roto(HTMLParser):
    """Collect small class-scoped sections, without scraping betting data."""
    void={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
    def __init__(self):
        super().__init__(convert_charrefs=True);self.stack=[];self.day="";self.cards=[]
    def handle_starttag(self,tag,kv):
        a=dict(kv); c=set(a.get("class","").split())
        if tag in self.void:return
        card=next((d["card"] for d in reversed(self.stack) if d["card"] is not None),None)
        side=next((d["side"] for d in reversed(self.stack) if d["side"]),None)
        if tag=="div" and {"lineup","is-nba"}<=c:
            card={"teams":{}, "sides":{}, "tip":""};self.cards.append(card)
        if ("lineup__team" in c or "lineup__list" in c):
            side="away" if "is-visit" in c else "home" if "is-home" in c else None
        if card and side and tag=="ul" and "lineup__list" in c:
            card["sides"][side]={"players":[],"state":"","stopped":False}
        row=card["sides"].get(side) if card and side else None
        if row and "lineup__title" in c:row["stopped"]=True
        if row and tag=="a" and a.get("href","").startswith("/basketball/player/") and not row["stopped"] and row["state"]:
            row["players"].append(a.get("title",""))
        self.stack.append(dict(tag=tag,c=c,card=card,side=side,txt=[]))
    def handle_startendtag(self,tag,attrs):
        if tag not in self.void:self.handle_starttag(tag,attrs);self.handle_endtag(tag)
    def handle_data(self,data):
        for d in self.stack:
            if d["c"] & {"page-title__secondary","lineup__abbr","lineup__time","lineup__status"}:d["txt"].append(data)
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i]["tag"]==tag:break
        else:return
        d=self.stack[i];del self.stack[i:]; c=d["c"];card=d["card"];side=d["side"];t=" ".join("".join(d["txt"]).split())
        if "page-title__secondary" in c and t.startswith("Starting lineups for "):self.day=t.removeprefix("Starting lineups for ")
        if not card:return
        if "lineup__time" in c:card["tip"]=t
        if side and "lineup__abbr" in c:card["teams"][side]=abbr(t)
        if side and "lineup__status" in c and side in card["sides"]:
            state={"confirmed lineup":"explicit","expected lineup":"projected"}.get(t.casefold(),"")
            card["sides"][side]["state"]=state

def roto_match(parser,g):
    t=instant(g["startTimeUTC"]).astimezone(ET)
    if datetime.strptime(parser.day,"%B %d, %Y").date()!=t.date():return {}
    candidates=[c for c in parser.cards if all(c["teams"].get(s)==abbr(g[s+"Team"]["abbrev"]) for s in SIDES)
                and c["tip"].replace(" ET","")==t.strftime("%I:%M %p").lstrip("0")]
    if len(candidates)!=1:return {}
    return {s:{"state":r["state"],"players":lineup(r["players"])} for s,r in candidates[0]["sides"].items() if r["state"]}

def timed_row(state,players,url,checked):
    return {"state":state if players else "pending","players":players,"url":url,"checked_at":checked.isoformat()}
def collect(g,contexts,rb,official,fetcher=fetch,clock=now_utc):
    gid=g["id"]; t=instant(g["startTimeUTC"]); quotes={s:{} for s in SIDES}
    u=ESPN_URL+gid;nba_url=NBA_GAMES+t.astimezone(ET).date().isoformat()
    pre=set()
    try:
        names,pregame=parse_espn(json.loads(fetcher(u)),g)
        if not pregame:return None
        pre.add(ESPN); obs=clock()
        for s in SIDES:quotes[s][ESPN]=timed_row("explicit",names.get(s,[]),u,obs)
    except (ValueError,KeyError,TypeError,OSError):pass
    try:
        match=nba_match(official,g)
        if match.get("gameStatus")!=1: return None
        nba_url=NBA_BOX+match["gameId"]+".json"
        try:
            doc=json.loads(fetcher(nba_url))
        except (ValueError, OSError):
            nba_url="https://www.nba.com/game/"+match["gameId"]+"/box-score"
            doc={"game":next_data(fetcher(nba_url))["game"]}
        names,pregame=parse_nba(doc,match,g)
        if not pregame:return None
        # The official game's status can corroborate that the match is still pregame,
        # even when the official page has not published explicit starters.
        pre.add(NBA);obs=clock()
        for s in SIDES:quotes[s][NBA]=timed_row("explicit",names.get(s,[]),nba_url,obs)
    except (ValueError,KeyError,TypeError,OSError):pass
    try:
        rot=roto_match(rb,g);obs=clock()
        for s,r in rot.items():quotes[s][ROTO]=timed_row(r["state"],r["players"],ROTO_URL,obs)
    except (ValueError,KeyError,TypeError,AttributeError):pass
    now=clock()
    if not pre or now>=t:return None
    result={"cutoff":g["startTimeUTC"],"checked_at":now.isoformat(),"pregame":True}
    for s in SIDES:
        q=quotes[s]
        for name,url in ((ESPN,u),(NBA,nba_url),(ROTO,ROTO_URL)):
            if name not in q:q[name]=timed_row("pending",[],url,now)
        absences=contexts.get(s,{}).get("official_availability") or {}
        out=[p["player"] for p in absences.get("players",[]) if p.get("status")=="Out"]
        result[s]={"team_id":g[s+"Team"]["id"],"sources":q,**resolve(q,out)}
    return result

def build(context,previous,fetcher=fetch,clock=now_utc):
    now=clock(); date=context["date"]; result={"schema_version":1,"date":date,"updated_at":now.isoformat(),"games":{}}
    prior=previous.get("games",{}) if previous.get("date")==date else {}
    targets=[]
    for g in context["games"]:
        gid=g["id"]; old=prior.get(gid,{}); t=instant(g["startTimeUTC"])
        if old.get("cutoff")==g["startTimeUTC"] and all(old.get(s,{}).get("team_id")==g[s+"Team"]["id"] for s in SIDES):
            result["games"][gid]=old
        if g["status"]=="scheduled" and now<t<=now+timedelta(hours=18):targets.append(g)
    if not targets:return result
    rb=Roto()
    try:rb.feed(fetcher(ROTO_URL))
    except (ValueError,OSError):pass
    by_day={}
    for day in {instant(g["startTimeUTC"]).astimezone(ET).date().isoformat() for g in targets}:
        try:by_day[day]=nba_schedule(fetcher(NBA_GAMES+day),day)
        except (ValueError, OSError, KeyError, TypeError):by_day[day]=[]
    for g in targets:
        gid=g["id"]; day=instant(g["startTimeUTC"]).astimezone(ET).date().isoformat()
        row=collect(g,context["contexts"].get(gid,{}),rb,by_day[day],fetcher,clock)
        if row:result["games"][gid]=row
    result["updated_at"]=clock().isoformat()
    return result

def stale_rows(result,now,max_age=timedelta(minutes=45)):
    """Games still pregame whose last successful check is too old to show.

    Mirrors the 45-minute rule in assets/js/nba/lineups.js so a run that
    could not revalidate a game says so instead of failing silently.
    """
    stale=[]
    for gid,row in result.get("games",{}).items():
        try:
            checked=instant(row["checked_at"]);cutoff=instant(row["cutoff"])
        except (KeyError,TypeError,ValueError):
            continue
        if now<cutoff and now-checked>max_age:stale.append(gid)
    return stale
