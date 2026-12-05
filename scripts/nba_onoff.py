"""Reconstruct on/off from ordered official NBA plays and game-book period starters."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import re
from subprocess import TimeoutExpired, run
from urllib.request import Request, urlopen

from nba_context import instant
from nba_lineups import ET, SIDES, NBA_GAMES, abbr, next_data, nba_schedule, nba_match, key
from nba_performance import collect_history

SOURCE = "https://www.nba.com/games"
WINDOWS = {"season": None, "ten": 10, "five": 5}
ZERO = [0] * 5  # centiseconds, points for/against, possessions for/against
LIMIT = 6_000_000


def download(url):
    with urlopen(Request(url, headers={"User-Agent": "SportsAnalyticsPro/1.0", "Accept-Encoding": "identity"}), timeout=12) as r:
        data = r.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Fuente NBA demasiado grande")
    return data


def clock(value):
    mt = re.fullmatch(r"PT(\d\d)M(\d\d)\.(\d\d)S", value)
    if not mt or int(mt[2]) >= 60:
        raise ValueError("Reloj NBA inválido")
    return int(mt[1]) * 6000 + int(mt[2]) * 100 + int(mt[3])


def played_seconds(value):
    mt = re.fullmatch(r"(\d{1,3}):([0-5]\d)", value)
    if not mt:
        raise ValueError("Minutos oficiales inválidos")
    return 60 * int(mt[1]) + int(mt[2])


def add(a, b):
    for i in range(5):
        a[i] += b[i]


def book_text(pdf):
    if not pdf.startswith(b"%PDF"):
        raise ValueError("Acta NBA no disponible")
    try:
        result = run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, timeout=15)
    except TimeoutExpired as exc:
        raise ValueError("Acta NBA excedió el tiempo de lectura") from exc
    if result.returncode:
        raise ValueError("Acta NBA ilegible")
    return result.stdout.decode("utf-8")


def aliases(player, short=False):
    first, last = player["firstName"], player["familyName"]
    values = {player.get("nameI", ""), first[:1] + last, first + last}
    if short:
        values.add(last)
    return {key(v) for v in values if key(v)}


def parse_five(text, roster):
    packed = key(text)
    solutions = set()
    lookup = {pid: aliases(p) for pid, p in roster.items()}

    def match(remaining, chosen):
        if not remaining and len(chosen) == 5:
            solutions.add(tuple(sorted(chosen)))
        if not remaining or len(chosen) == 5 or len(solutions) > 1:
            return
        for pid, options in lookup.items():
            if pid not in chosen:
                for option in options:
                    if remaining.startswith(option):
                        match(remaining[len(option):], chosen + [pid])
    match(packed, [])
    if len(solutions) != 1:
        raise ValueError("Quinteto del período ambiguo")
    return set(solutions.pop())


def read_starters(text, teams, roster, periods, book_day):
    start = re.search(r"\b(\d{1,2}),\s+(\d{4})\b", text[:1200])
    expected_date = datetime.strptime(book_day, "%Y%m%d")
    if (not start or (int(start[1]), int(start[2])) != (expected_date.day, expected_date.year)
            or not re.search(r"\b" + expected_date.strftime("%B") + r"\b", text[:1200], re.I)):
        raise ValueError("Fecha del acta NBA no coincide")
    out = {}
    for page in text.split("\f"):
        lines = re.findall(r"^\s*([^\n]+?)\s+Starters:\s*([^\n]+)$", page, re.M | re.I)
        if not lines:
            continue
        header = page.split("Starters:", 1)[0]
        quarter = re.search(r"\b([1-4])(?:st|nd|rd|th)\s+QUARTER\s*$", header, re.M | re.I)
        overtime = re.search(r"^\s*(?:(\d+)(?:st|nd|rd|th)\s+)?(?:OVERTIME(?: PERIOD)?|OT)(?:\s+(\d+))?\s*$", header, re.M | re.I)
        if not quarter and not overtime:
            raise ValueError("Período inicial del acta no reconocido")
        period = int(quarter[1]) if quarter else 4 + int(overtime[1] or overtime[2] or 1)
        if len(lines) != 2:
            raise ValueError("Acta sin dos quintetos")
        row = {}
        for team, names in lines:
            found = [tid for tid, details in teams.items() if key(team) == key(details["teamName"])]
            if len(found) != 1 or found[0] in row:
                raise ValueError("Equipos del acta no coinciden")
            row[found[0]] = parse_five(names, roster[found[0]])
        if period in out and out[period] != row:
            raise ValueError("Quintetos contradictorios dentro del acta")
        out[period] = row
    if set(out) != set(range(1, periods + 1)):
        raise ValueError("Falta un quinteto al inicio de período")
    return out


def from_book(text, teams, roster, starts):
    """Replay independent printed score/substitutions; verify web allocation."""
    values={t:{pid:[0,0] for pid in roster[t]} for t in teams}
    away,home=teams
    current={t:0 for t in teams}
    starters=None
    period=0
    for page in text.split("\f"):
        header,sep,_=page.partition("Starters:")
        if not sep:
            continue
        q=re.search(r"\b([1-4])(?:st|nd|rd|th)\s+QUARTER\s*$",header,re.M|re.I)
        ot=re.search(r"^\s*(?:(\d+)(?:st|nd|rd|th)\s+)?(?:OVERTIME(?: PERIOD)?|OT)(?:\s+(\d+))?\s*$",header,re.M|re.I)
        n=int(q[1]) if q else 4+int(ot[1] or ot[2] or 1)
        if n!=period:
            if n!=period+1:
                raise ValueError("Orden de períodos del acta inválido")
            starters={t:set(v) for t,v in starts[n].items()}
            period=n
        for ln in page.splitlines():
            timestamp=re.match(r"^\s*\d{0,2}:\d{2}(?:\.\d+)?\s+",ln)
            if not timestamp:
                continue
            data=ln[timestamp.end():]
            cb=re.search(r"\bSUB:\s*(.+?)\s+FOR\s+(.+?)\s*$",data,re.I)
            if cb:
                choices=[]
                for t in teams:
                    try:
                        enter=game_name(cb[1],roster[t],roster[t].keys()-starters[t])
                        leave=game_name(cb[2],roster[t],starters[t])
                    except ValueError:
                        continue
                    choices.append((t,enter,leave))
                if len(choices)!=1:
                    raise ValueError("Sustitución impresa ambigua")
                t,enter,leave=choices[0]
                starters[t].remove(leave);starters[t].add(enter)
            scoreboard=re.search(r"(?<!\S)(\d{1,3})-(\d{1,3})\s+(?:TIE|[+-]\d+\*?)(?!\S)",data)
            if not scoreboard:
                continue
            for t, value in ((home,int(scoreboard[1])),(away,int(scoreboard[2]))):
                delta=value-current[t]
                if not 0<=delta<=3:
                    raise ValueError("Marcador impreso no conciliado")
                current[t]=value
                if delta:
                    for tid in teams:
                        for pid in starters[tid]:
                            values[tid][pid][0 if tid==t else 1]+=delta
    if current!={t:teams[t]["score"] for t in teams}:
        raise ValueError("Resultado impreso no coincide")
    return values


def game_name(value, roster, allowed):
    matches = {pid for pid in allowed if key(value) in aliases(roster[pid], short=True)}
    if len(matches) != 1:
        raise ValueError("Jugador de sustitución ambiguo")
    return matches.pop()


def event_team(action, teams, roster):
    tid = action.get("teamId")
    if tid in teams:
        return tid
    person = action.get("personId")
    if person in teams:
        return person
    if isinstance(person, int) and person > 0:
        matched = [t for t in teams if person in roster[t]]
        if len(matched) == 1:
            return matched[0]
    tricode=action.get("teamTricode")
    desc=action.get("description","").casefold()
    matches=[t for t,team in teams.items() if tricode==team["teamTricode"]
             or desc.startswith(team["teamName"].casefold()+" ")]
    return matches[0] if len(matches)==1 else None


def free_throw(action):
    """Return (number,total) only for a regular trip to the line."""
    desc = (action.get("subType", "") + " " + action.get("description", "")).lower()
    if any(w in desc for w in ("technical", "flagrant", "clear path", "away from play", "take foul")):
        return None
    seq = re.search(r"\b([1-3]) of ([1-3])\b", action.get("subType", ""))
    return tuple(map(int, seq.groups())) if seq else None


def replay(page, text, expected):
    g, pbp = page["game"], page["playByPlay"]
    if str(g["gameId"]) != str(pbp["gameId"]) or g["gameStatus"] != 3 or g["period"] < 4:
        raise ValueError("El juego oficial no es final")
    if instant(g["gameTimeUTC"]) != instant(expected["startTimeUTC"]):
        raise ValueError("Hora NBA distinta del calendario")
    code = g["gameCode"]
    if not re.fullmatch(r"\d{8}/[A-Z]{6}", code):
        raise ValueError("Código del acta NBA inválido")
    teams, roster, side_by = {}, {}, {}
    for side in SIDES:
        t, exp = g[side+"Team"], expected[side+"Team"]
        tid = t["teamId"]
        if abbr(t["teamTricode"]) != abbr(exp["abbrev"]) or t["score"] != exp["score"]:
            raise ValueError("Equipo o marcador final NBA no coincide")
        teams[tid] = t
        roster[tid] = {p["personId"]:p for p in t["players"]
                       if p.get("statistics", {}).get("minutes") and not p.get("comment")}
        side_by[tid] = exp["id"]
        if len(roster[tid]) < 5 or len(t["periods"]) != g["period"]:
            raise ValueError("Box score individual NBA incompleto")
    if len(teams) != 2:
        raise ValueError("Equipos NBA ambiguos")
    away, home = teams
    opponent = {away: home, home: away}
    starts = read_starters(text, teams, roster, g["period"], code.split("/")[0])
    official_score = from_book(text, teams, roster, starts)
    player_values = {t:{p:[ZERO.copy(),ZERO.copy()] for p in roster[t]} for t in teams}
    totals = {t:ZERO.copy() for t in teams}
    score={away:0,home:0}
    lineups, prev, open_period, periods_done = None, 0, 0, 0
    miss, control = None, None

    def credit(t, data):
        add(totals[t], data)
        for player, buckets in player_values[t].items():
            add(buckets[0 if player in lineups[t] else 1], data)

    def poss(t):
        nonlocal control, miss
        credit(t,[0,0,0,1,0])
        credit(opponent[t],[0,0,0,0,1])
        control, miss = None, None

    actions = pbp["actions"]  # Same clock follows official listing, not actionNumber (revisions can reorder IDs).
    if not actions:
        raise ValueError("Secuencia NBA vacía")
    for idx,a in enumerate(actions):
        period, at = a["period"], clock(a["clock"])
        typ, subtype = a["actionType"], a.get("subType","")
        if typ == "period" and subtype == "start":
            if open_period or period != periods_done + 1 or at != (72000 if period <= 4 else 30000):
                raise ValueError("Inicio de período inconsistente")
            lineups, prev, open_period = {t:set(p) for t,p in starts[period].items()}, at, period
            miss, control = None, None
            continue
        admin_boundary = ((period == periods_done + 1 and at == (72000 if period <= 4 else 30000))
                          or (period == periods_done and at == 0))
        if (not open_period and admin_boundary and typ in {"Instant Replay","Timeout",""}
                and all(str(a.get(field,"")) in {"",str(score[t])}
                        for t,field in ((away,"scoreAway"),(home,"scoreHome")))):
            continue
        if period != open_period or at > prev:
            raise ValueError(f"Orden del reloj no verificable P{period}/{open_period} {typ} {at}/{prev}")
        for t in teams:
            credit(t,[prev-at,0,0,0,0])
        prev = at
        tid = event_team(a,teams,roster)
        current = dict(score)
        for t,k in ((away,"scoreAway"),(home,"scoreHome")):
            digit = str(a.get(k, ""))
            if digit.isdigit():
                value = int(digit)
                diff = value - score[t]
                if not 0 <= diff <= 3:
                    raise ValueError("Marcador corregido o salto de anotación")
                current[t] = value
                if diff:
                    credit(t,[0,diff,0,0,0])
                    credit(opponent[t],[0,0,diff,0,0])
        if typ == "Substitution":
            sub = re.fullmatch(r"SUB:\s*(.+?)\s+FOR\s+(.+)",a["description"],re.I)
            if tid not in teams or not sub:
                raise ValueError("Sustitución sin identificar")
            enter = game_name(sub[1],roster[tid],roster[tid].keys()-lineups[tid])
            leave = game_name(sub[2],roster[tid],lineups[tid])
            lineups[tid].remove(leave);lineups[tid].add(enter)
        elif typ in {"Made Shot", "Missed Shot", "Heave"}:
            if tid not in teams:
                raise ValueError("Tiro sin equipo")
            control, miss = tid, None
            if current[tid] > score[tid]:
                extra = False
                for nxt in actions[idx+1:]:
                    if nxt["period"] != period or nxt["clock"] != a["clock"] or nxt["actionType"] in {"Made Shot","Missed Shot","Turnover"}:
                        break
                    if nxt["actionType"]=="Free Throw" and event_team(nxt,teams,roster)==tid and free_throw(nxt)==(1,1):
                        extra = True;break
                if not extra:
                    poss(tid)
            else:
                miss = tid
        elif typ == "Free Throw":
            seq = free_throw(a)
            if seq:
                if tid not in teams:
                    raise ValueError("Tiro libre sin equipo")
                control = tid
                number, total = seq
                if number == total:
                    if current[tid] > score[tid]:
                        poss(tid)
                    else:
                        miss = tid
                else:
                    miss = None
        elif typ == "Rebound" and miss:
            if tid in teams:
                if tid != miss:
                    poss(miss)
                else:
                    control = tid
                miss = None
        elif typ == "Turnover":
            if tid not in teams:
                raise ValueError("Pérdida sin equipo verificable")
            poss(tid)
        elif typ == "period" and subtype == "end":
            if at:
                raise ValueError("Período incompleto")
            if miss is not None or control is not None:
                poss(miss or control)
            for t in teams:
                official = teams[t]["periods"][:period]
                if [q["period"] for q in official] != list(range(1,period+1)) or sum(q["score"] for q in official)!=current[t]:
                    raise ValueError("El marcador por período no concilia")
            open_period = 0
            periods_done += 1
        score = current
    if periods_done != g["period"] or open_period or score != {t:teams[t]["score"] for t in teams}:
        raise ValueError("Marcador o duración final no conciliados")
    for tid,t in teams.items():
        sums=t["statistics"]
        rough = sums["fieldGoalsAttempted"] + .44*sums["freeThrowsAttempted"] - sums["reboundsOffensive"] + sums["turnovers"]
        if abs(totals[tid][3] - rough) > max(6,g["period"]+1) or abs(totals[tid][3] - totals[tid][4]) > g["period"]:
            raise ValueError("Recuento de posesiones no verificable")
        for pid,(on,off) in player_values[tid].items():
            stats=roster[tid][pid]["statistics"]
            if abs(on[0]/100 - played_seconds(stats["minutes"])) > 1.1 or on[1:3]!=official_score[tid][pid]:
                raise ValueError(f"Minutos o reparto de puntos no concilian para {roster[tid][pid]['familyName']}")
            if any(a+b!=c for a,b,c in zip(on,off,totals[tid])):
                raise ValueError("Valores de cancha y banco no cierran")
    return {"nba_id":g["gameId"], "teams":{
        side_by[t]:{"totals":totals[t],"absent":{
            str(p["personId"]):p["firstName"]+" "+p["familyName"]
            for p in teams[t]["inactives"]+teams[t]["players"]
            if p["personId"] not in roster[t] and p.get("firstName") and p.get("familyName")
        },"players":{str(pid):{
            "name":p["firstName"]+" "+p["familyName"],"on":player_values[t][pid][0],"off":player_values[t][pid][1]}
            for pid,p in roster[t].items() if player_values[t][pid][0][0]>0}}
        for t in teams}}


def match_report(expected, matches, fetch_bytes=download):
    match = nba_match(matches, expected)
    gid = str(match["gameId"])
    page = next_data(fetch_bytes("https://www.nba.com/game/"+gid+"/play-by-play").decode("utf-8"))
    day, pair = page["game"]["gameCode"].split("/")
    if (str(page["game"]["gameId"]) != gid or not re.fullmatch(r"\d{8}",day)
            or day != instant(expected["startTimeUTC"]).astimezone(ET).strftime("%Y%m%d")
            or pair != "".join(abbr(expected[s+"Team"]["abbrev"]) for s in SIDES)
            or not re.fullmatch(r"[A-Z]{6}",pair)):
        raise ValueError("Vínculo del acta no verificable")
    url = f"https://statsdmz.nba.com/pdfs/{day}/{day}_{pair}_book.pdf"
    game = replay(page,book_text(fetch_bytes(url)),expected)
    return game


def summarize(matches, boxes, team, players):
    rows = {pid:{k:{"games":0,"values":ZERO.copy()} for k in ("on","off","absent")} for pid in players}
    verified = 0
    for match in matches:
        entry = boxes.get(match["id"])
        if not entry:
            continue
        verified += 1
        t = entry["teams"][team]
        for pid,data in t["players"].items():
            for bucket in ("on","off"):
                value=data[bucket]
                if value[0] > 0 or any(value[1:]):
                    rows[pid][bucket]["games"]+=1
                    add(rows[pid][bucket]["values"],value)
        for pid in t["absent"].keys() - t["players"].keys():
            rows[pid]["absent"]["games"]+=1
            add(rows[pid]["absent"]["values"],t["totals"])
    return {"expected":len(matches),"verified":verified,"players":rows}


def build(context, fetch, fetch_bytes=download, read_cache=lambda g:None, write_cache=lambda g,b:None,
          on_error=lambda g,e:None):
    histories,candidates=collect_history(context,fetch)
    dates={instant(e["startTimeUTC"]).astimezone(ET).date().isoformat() for e in candidates.values()}
    def schedule(day):
        try:
            return day,nba_schedule(fetch_bytes(NBA_GAMES+day).decode("utf-8"),day)
        except (OSError,KeyError,ValueError,TypeError):
            return day,[]
    uncached={}
    boxes={}
    for gid,g in candidates.items():
        cached=read_cache(g)
        if cached is None:
            uncached[gid]=g
        else:
            boxes[gid]=cached
    needed={instant(g["startTimeUTC"]).astimezone(ET).date().isoformat() for g in uncached.values()}
    with ThreadPoolExecutor(max_workers=5) as pool:
        days=dict(pool.map(schedule,sorted(dates & needed)))
    def read(g):
        try:
            day=instant(g["startTimeUTC"]).astimezone(ET).date().isoformat()
            x=match_report(g,days[day],fetch_bytes)
            write_cache(g,x)
            return g["id"],x
        except (OSError,KeyError,ValueError,TypeError,IndexError,AttributeError) as e:
            on_error(g,e)
            return g["id"],None
    with ThreadPoolExecutor(max_workers=5) as pool:
        boxes.update(pool.map(read,uncached.values()))
    report={}
    for g in context["games"]:
        gid=g["id"]
        row=report[gid]={"cutoff":g["startTimeUTC"],"teams":{}}
        for side in SIDES:
            tid=g[side+"Team"]["id"]
            data=row["teams"][side]={"team_id":tid,"players":{},"windows":None}
            h=histories[(tid,g["season_type"])]
            if h is None:
                continue
            past=sorted([e for e in h if e["id"]!=gid and e["time_valid"] and e["status"]=="final"
                         and e["season_type"]==g["season_type"] and instant(e["startTimeUTC"])<instant(g["startTimeUTC"])],
                        key=lambda e:(instant(e["startTimeUTC"]),e["id"]),reverse=True)
            if len(past)!=context["contexts"][gid][side]["windows"]["season"]["n"]:
                continue
            labels={}
            for e in past:
                b=boxes.get(e["id"])
                if b:
                    t=b["teams"][tid]
                    for pid,name in t["absent"].items():
                        labels.setdefault(pid,name)
                    for pid,p in t["players"].items():
                        labels.setdefault(pid,p["name"])
            data.update(players=labels,windows={w:summarize(past[:n],boxes,tid,labels) for w,n in WINDOWS.items()})
    return {"schema_version":1,"date":context["date"],"source":"NBA",
            "updated_at":datetime.now(timezone.utc).isoformat(),"games":report,
            "coverage":{"expected":len(boxes),"verified":sum(b is not None for b in boxes.values())}}
