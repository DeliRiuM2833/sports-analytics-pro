"""Private chronological evaluation of football corners and yellow-card totals.

Uses only identity-matched, verified regulation finals. All features are taken
from earlier Caracas days. The last ~35% of the event ordering is reserved
for evaluation; the cutoff never splits a Caracas day. Outcomes from finished
earlier days can enter later fits, as in an operational rolling forecast.
The source is a retrospective snapshot, not evidence of historic publication.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import exp, sqrt
from pathlib import Path
import argparse
import json
import random
from statistics import fmean, variance
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Caracas")
MARKETS = {"corners": (8.5, 9.5, 10.5), "yellow_cards": (3.5, 4.5, 5.5)}
MIN_LEAGUE = 24
MIN_TEAM = 5
RECENT_TEAM = 10
SHRINK = 8
MIN_EVAL = 50
MIN_DAYS = 10
BOOTSTRAPS = 3000
BASE = Path("data/futbol")


@dataclass(frozen=True)
class Match:
    league: str
    key: str
    start: datetime
    home: str
    away: str
    counts: tuple[int, int]

    @property
    def day(self):
        return self.start.astimezone(ZONE).date()

    @property
    def total(self):
        return sum(self.counts)


def pack(tactics, history, market):
    if tactics.get("source") != "PitchAPI" or history.get("source") != "PitchAPI":
        raise ValueError("Se requiere el historial de PitchAPI")
    matches = []
    for code, competition in tactics["competitions"].items():
        history_comp = history["competitions"].get(code, {})
        if (not competition.get("season") or not competition.get("league_id")
                or competition["season"] != history_comp.get("season")
                or competition["league_id"] != history_comp.get("league_id")):
            continue
        for key, row in competition["events"].items():
            official = history_comp.get("events", {}).get(key, {})
            if row.get("regulation") is not True or official.get("status") != "verified":
                continue
            proof = row.get("signature")
            identity = [row.get(k) for k in ("start", "home", "away")]
            if (not isinstance(proof, list) or len(proof) != 5 or proof[:3] != identity
                    or proof != official.get("signature") or identity[1] == identity[2]
                    or not all(isinstance(k, str) and k for k in identity)):
                continue
            start = datetime.fromisoformat(identity[0])
            if start.tzinfo is None:
                continue
            counts = tuple(row.get("metrics", {}).get(side, {}).get(market) for side in ("home", "away"))
            if not all(type(v) is int and 0 <= v <= (90 if market == "corners" else 50) for v in counts):
                continue
            matches.append(Match(code, key, start, identity[1], identity[2], counts))
    return sorted(matches, key=lambda m: (m.start, m.league, m.key))


def team_form(team, prior, means):
    recent = [m for m in prior if team in (m.home, m.away)][-RECENT_TEAM:]
    if len(recent) < MIN_TEAM:
        return None
    own, allowed = [], []
    for m in recent:
        side = int(team == m.away)
        own.append(m.counts[side] / means[side])
        allowed.append(m.counts[1-side] / means[1-side])
    return tuple((sum(x)+SHRINK)/(len(x)+SHRINK) for x in (own, allowed))


def over_probability(mean, dispersion, line):
    # Negative binomial handles league count variance above Poisson.
    # Dispersion is estimated only from preceding days; zero gives Poisson.
    if dispersion > 1e-8:
        shape = 1/dispersion
        p = shape/(shape+mean)
        mass = p**shape
    else:
        shape, p, mass = 0, 0, exp(-mean)
    cdf = mass
    for k in range(1, int(line)+1):
        mass *= ((k-1+shape)*(1-p) if shape else mean)/k
        cdf += mass
    return max(0, min(1, 1-cdf))


def project(game, source, lines):
    prior = [m for m in source if m.league == game.league and m.day < game.day
             and m.start + timedelta(hours=4) <= game.start]
    if len(prior) < MIN_LEAGUE:
        return None
    means = tuple(fmean(m.counts[i] for m in prior) for i in range(2))
    if min(means) <= 0:
        return None
    home, away = team_form(game.home, prior, means), team_form(game.away, prior, means)
    if home is None or away is None:
        return None
    totals = [m.total for m in prior]
    base = sum(means)
    candidate = means[0]*sqrt(home[0]*away[1])+means[1]*sqrt(away[0]*home[1])
    dispersion = min(.25, max(0, (variance(totals)-base)/(base*base)))
    return dict(reference=base, estimate=candidate,
                p_ref=[(sum(v>line for v in totals)+.5)/(len(totals)+1) for line in lines],
                p_est=[over_probability(candidate,dispersion,line) for line in lines])


def score(game, forecast, lines):
    out = [int(game.total>line) for line in lines]
    return dict(league=game.league, day=game.day.isoformat(), id=game.key,
                actual=game.total, **forecast,
                err_ref=[(a-b)**2 for a,b in zip(forecast["p_ref"],out)],
                err_est=[(a-b)**2 for a,b in zip(forecast["p_est"],out)])


def measures(rows, lines):
    if not rows:
        return {"n": 0, "days": 0}
    day_deltas = defaultdict(list)
    for row in rows:
        day_deltas[row["day"]].append(fmean(row["err_est"])-fmean(row["err_ref"]))
    sums = [(sum(items), len(items)) for items in day_deltas.values()]
    rng = random.Random(731)
    boot = []
    for _ in range(BOOTSTRAPS):
        draw = rng.choices(sums, k=len(sums))
        boot.append(sum(d[0] for d in draw)/sum(d[1] for d in draw))
    boot.sort()
    interval = [boot[int(.025*BOOTSTRAPS)],boot[int(.975*BOOTSTRAPS)]]
    lines_report = {str(line): {k: fmean(r["err_"+k][i] for r in rows) for k in ("est","ref")} for i,line in enumerate(lines)}
    brier = {k:fmean(fmean(r["err_"+k]) for r in rows) for k in ("est","ref")}
    mae = {k:fmean(abs(r["actual"]-r[f]) for r in rows) for k,f in (("est","estimate"),("ref","reference"))}
    return dict(n=len(rows),days=len(day_deltas),brier=brier,mae=mae,brier_lines=lines_report,
                delta_interval_95=interval)


def audit(matches, cutoff, lines):
    test = [m for m in matches if m.day >= cutoff]
    rows = []
    dropped = Counter()
    for m in test:
        p = project(m,matches,lines)
        if p is None:
            dropped[m.league] += 1
            continue
        rows.append(score(m,p,lines))
    overall = measures(rows,lines)
    if overall["n"] < MIN_EVAL or overall["days"] < MIN_DAYS:
        reason = "muestra_insuficiente"
    elif overall["brier"]["est"] >= overall["brier"]["ref"]:
        reason = "no_supera_referencia"
    elif overall["delta_interval_95"][1] >= 0:
        reason = "mejora_no_concluyente"
    else:
        reason = "habilitable_como_experimental"
    leagues = {}
    for league in sorted({m.league for m in matches}):
        group = [r for r in rows if r["league"]==league]
        leagues[league]=dict(skipped=dropped[league], available=sum(m.league==league for m in matches),
                             metrics=measures(group,lines) if group else {"n": 0, "days": 0})
    return dict(total_available=len(matches),holdout=len(test),skipped=sum(dropped.values()),
                lines=lines,verdict=reason,overall=overall,by_league=leagues,rows=rows)


def date_cut(matches):
    # Withhold the entire boundary day, including games before the boundary index.
    return matches[int(len(matches)*.65)].day


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=Path("build/futbol/corners-cards-review.json"))
    args=parser.parse_args()
    h=json.loads((BASE/"history.json").read_text())
    t=json.loads((BASE/"tactics.json").read_text())
    data={m:pack(t,h,m) for m in MARKETS}
    primary=data["corners"]
    if len(primary)<MIN_LEAGUE:
        raise SystemExit("Sin datos de córners suficientes para establecer el corte común")
    cutoff=date_cut(primary)
    report=dict(experimental=True,cutoff_caracas=cutoff.isoformat(),source_updated_at=t["updated_at"],
                method="retrospective_walk_forward_by_caracas_day_v1",
                markets={market:audit(rows,cutoff,MARKETS[market]) for market,rows in data.items()})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:{key:v for key,v in result.items() if key not in ("by_league","rows")}
                      for k,result in report["markets"].items()},ensure_ascii=False))
    print("Fecha de corte Caracas:", report["cutoff_caracas"])


if __name__=="__main__":
    main()
