"""Paired, unpublished experiment for the official NHL final winner."""
from collections import Counter
from math import isfinite
from statistics import mean

VERSION = 'nhl-winner-xg-lineups-goalies-v1'
# Indices in model_score_suite.FEATURES. No rest or special-teams covariates.
FEATURES = {
    'xg': (0,),
    'xg_lineups': (0, 4),
    'xg_lineups_goalies': (0, 4, 2),
}
LABELS = {'xg': 'Solo xG', 'xg_lineups': 'xG + alineaciones y bajas',
          'xg_lineups_goalies': 'xG + alineaciones, bajas y porteros',
          'coin_flip': '50/50'}
MIN_TRAIN = 20  # Candidate can collect experimental forecasts; not a validation threshold.
MIN_EVALUATED = 50
MIN_DATES = 10


def project(row, indexes):
    return {**row, 'score_x': {side: [row['score_x'][side][i] for i in indexes]
                              for side in ('home', 'away')}}


def fit(train, engine):
    return {k: engine.fit([project(r, indexes) for r in train],
                          features=[engine.FEATURES[i] for i in indexes],
                          minimum=MIN_TRAIN, version=VERSION)
            for k, indexes in FEATURES.items()}


def forecast(row, models, engine):
    values = {k: engine.predict(models[k], project(row, ix)['score_x'])['probabilities']['home_win']
              for k, ix in FEATURES.items()}
    return {**values, 'coin_flip': .5}


def report(observations, coverage, coverage_by_day, issues):
    def metrics(games):
        if not games:
            return {'games': 0, 'brier': {}, 'calibration': {}}
        brier = {}; calibration = {}
        for k in LABELS:
            brier[k] = mean((o['probabilities'][k]-o['home_win'])**2 for o in games)
            groups = [[] for _ in range(5)]
            for o in games:
                groups[min(4, int(5*o['probabilities'][k]))].append(o)
            calibration[k] = [
                {'n': len(group), 'predicted': mean(o['probabilities'][k] for o in group),
                 'observed': mean(o['home_win'] for o in group)}
                for group in groups if group]
        return {'games': len(games), 'brier': brier, 'calibration': calibration}
    dates = sorted({o['date'] for o in observations})
    return {'version': VERSION, 'experimental': True, 'coverage': dict(coverage),
            'coverage_by_day': {k: dict(v) for k, v in sorted(coverage_by_day.items())},
            'fit_issues': issues, 'review_threshold_met': len(observations)>=MIN_EVALUATED and len(dates)>=MIN_DATES,
            'training_minimum': MIN_TRAIN, 'dates': len(dates), 'overall': metrics(observations),
            'days': {d: metrics([o for o in observations if o['date']==d]) for d in dates},
            'observations': observations, 'coverage_note': 'Cohorte común: requiere alineaciones y porteros verificables en ambos equipos.'}


def compare(ledger, rows, schedule, now, source_head, *, instant, day, before,
            stamp, valid_publication, engine, capture_at=None):
    current = {str(g['id']): g for g in schedule['games']}
    # Existing certified score rows can warm up the model; no historical forecast is counted.
    historical = {r['game_id']: r for r in rows['scores']}
    labels = {**historical, **{r['game_id']: r for r in rows['winner_inputs']}}
    coverage = Counter(); coverage_by_day = {}; observations=[]; cache={}; issues={}
    for gid, e in ledger['games'].items():
        ident=e['identity']; start=instant(ident['start_time_utc']); date=day(ident['start_time_utc'])
        daily=coverage_by_day.setdefault(date, Counter())
        count=lambda kind: (coverage.update([kind]), daily.update([kind]))
        count('tracked')
        group=e.get('experiments', {})
        existing=group.get(VERSION)
        source=e['components'].get('winner_inputs')
        if not source: count('missing_verified_inputs')
        else: count('input_captured')
        if e.get('review'):
            count('needs_review')
            continue
        if existing:
            count('forecast_registered')
            if (not valid_publication(existing, ident['start_time_utc']) or
                not source or not valid_publication(source, ident['start_time_utc']) or
                existing['body'].get('input_sha256') != source['sha256'] or
                instant(source['publication']['committed_at'])>instant(existing['publication']['committed_at'])):
                count('publication_pending' if now<start else 'publication_missing_or_late')
                continue
            probs=existing['body']['probabilities']
            if not all(type(p) in (int,float) and isfinite(p) and 0<=p<=1 for p in probs.values()) or set(probs)!=set(LABELS) or probs['coin_flip']!=.5:
                raise ValueError('Pronóstico experimental inválido')
            count('published_before_start')
            r=labels.get(gid)
            if e.get('frozen') and r:
                count('evaluated')
                observations.append({'game_id':gid,'date':date,'probabilities':probs,
                                     'home_win':int(r['goals']['home']>r['goals']['away'])})
            continue
        g=current.get(gid)
        # Source snapshots used by the extractor already have verified pregame commits.
        # The new derived input and its forecast may be written together; neither
        # counts unless Git subsequently proves both were published before the game.
        fresh=(source and source.get('publication') is None and capture_at is not None and
               source['body'].get('generated_at')==capture_at.isoformat() and capture_at<=now and
               instant(source['body']['rows']['input_available_at'])<capture_at)
        published=(source and valid_publication(source,ident['start_time_utc']) and
                   instant(source['publication']['committed_at'])<now)
        if (not (published or fresh) or not ledger.get('schedule_current') or e.get('frozen') or not g or
            g.get('gameState') not in {'FUT','PRE'} or (start-now).total_seconds()<=90):
            if source and now>=start: count('no_pregame_forecast')
            continue
        key=(ident['season'],date)
        if key not in cache:
            try:
                train=before(list(labels.values()),now,ident['season'],date)
                cache[key]=(fit(train,engine),len(train))
            except ValueError as error:
                cache[key]=None; issues[str(key)]=str(error)
        if cache[key] is None:
            count('training_unavailable'); continue
        models,n=cache[key]
        try:
            probs=forecast(source['body']['rows'],models,engine)
        except ValueError as error:
            count('forecast_failed'); issues[gid]=str(error); continue
        body={'identity':ident,'version':VERSION,'generated_at':now.isoformat(),
              'training_cutoff':now.isoformat(),'source_head':source_head,'input_sha256':source['sha256'],
              'training_games':n,'model_training_hashes':{k:m['training_sha256'] for k,m in models.items()},
              'probabilities':probs}
        e.setdefault('experiments', {})[VERSION]=stamp(body);count('forecast_registered');count('publication_pending')
    return report(observations,coverage,coverage_by_day,issues)
