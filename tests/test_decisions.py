"""Synthetic acceptance/rejection cases only; execute in Actions, never real metrics."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from decision_center import build, price, VERSIONS, SCORE_SCOPE, SCORE_MARKETS
from model_goals import fingerprint
from model_suite_metrics import aggregate
from build_model_candidate import identity
import json


def fixture():
    now = datetime(2026, 11, 14, 21, 0, tzinfo=timezone.utc)
    game = dict(id=2026020999, season=20262027, gameType=2, startTimeUTC='2026-11-15T00:00:00Z',
                gameState='FUT', neutralSite=False, homeTeam=dict(id=1, abbrev='AAA'), awayTeam=dict(id=2, abbrev='BBB'))
    schedule = dict(date='2026-11-14', updated_at=now.isoformat(), games=[game])
    probabilities = {k: .6 for k in SCORE_MARKETS}
    pred = dict(probabilities=probabilities, means=dict(home=3., away=2., total=5.),
                intervals={k: dict(lower=0, upper=9, nominal_mass=.9) for k in ('home', 'away', 'total')}, extrapolation=[])
    observations = [dict(game_id=str(i), target_day='2026-10-'+str(1+i//5).zfill(2),
        truth={k: 1 for k in SCORE_MARKETS}, values=dict(home=3, away=2, total=5), prediction=pred,
        refs=dict(constant=pred, xg_only=pred)) for i in range(50)]
    e = aggregate(observations)
    checks = dict(status='passed', source_fingerprint='a'*64)
    review = dict(model_version=VERSIONS['core_score'], source_fingerprint=checks['source_fingerprint'],
                  reviewed_at='2026-11-14T20:00:00Z', review_note='SYNTHETIC TEST REVIEW, NOT A REAL APPROVAL',
                  reviewed_evaluation=e, evaluation_sha256=fingerprint(e))
    output = dict(prediction=pred)
    def stamp(body):
        sha = fingerprint(body)
        return dict(body=body, sha256=sha, publication=dict(commit='b'*40, committed_at='2026-11-14T20:31:00Z', sha256=sha))
    features = stamp(dict(generated_at='2026-11-14T20:00:00Z', rows={'synthetic': True}))
    model = dict(version=VERSIONS['core_score'], training_game_ids=[str(i) for i in range(50)], training_cutoff='2026-11-14T20:20:00Z')
    model_sha = fingerprint(model)
    forecast = stamp(dict(**identity(game), model_version=VERSIONS['core_score'], scope=SCORE_SCOPE, input_sha256=features['sha256'],
        generated_at='2026-11-14T20:30:00Z', training_cutoff=model['training_cutoff'], source_head='c'*40, model_ids={k:model_sha for k in ('model','constant','xg_only')}, output=output))
    entry = dict(identity=identity(game), frozen=False, features=features, forecast=forecast)
    state = dict(schema_version=1, model_version=VERSIONS['core_score'], scope=SCORE_SCOPE, phase='shadow_core_score',
        date=schedule['date'], updated_at=now.isoformat(), confidence=None, evaluation_kind='prospective_published_frozen_predictions_only',
        counts=dict(evaluated=50, review_cases=0, publication_errors=0), public_predictions_enabled=True,
        programming_checks=checks, evaluation=e, games={str(game['id']): dict(identity=identity(game), scope_eligible=True,
            frozen=False, review=None, published_forecast=output, publication_verified=True)})
    ledger = dict(model_version=VERSIONS['core_score'], models={model_sha: model}, games={str(game['id']): entry})
    return dict(schedule=schedule, states=dict(core=state, suite=None), ledgers=dict(core=ledger),
                reviews=dict(channels=dict(core_score=review)), checks=checks, now=now, verify=lambda *a: None)


def player_fixture():
    args=fixture();args['states']['core']['public_predictions_enabled']=False
    g=args['schedule']['games'][0];gid=str(g['id']);now=args['now'].isoformat()
    pred=dict(mean=2.8,probabilities={'1.5':.65,'2.5':.55,'3.5':.35},interval=dict(lower=0,upper=7,nominal_mass=.9),
              conditional_on_participation=True,extrapolation=[])
    normalized=dict(probabilities=pred['probabilities'],means=dict(shots=2.8),intervals=dict(shots=pred['interval']))
    observations=[dict(game_id=str(i//4),target_day='2026-10-'+str(1+i//20).zfill(2),truth={'1.5':1,'2.5':1,'3.5':0},
        values=dict(shots=3),prediction=normalized,refs=dict(constant=normalized,prior_rate=normalized)) for i in range(200)]
    evaluation=aggregate(observations,True)
    suite=json.loads((Path(__file__).parent/'fixtures/model-suite.json').read_text())
    suite.update(date=args['schedule']['date'],updated_at=now,public_predictions_enabled=True,enabled_channels=['shots'],programming_checks=args['checks'])
    suite['evaluation']['shots']=evaluation;suite['counts']['shots'].update(captured=50,registered=50,frozen=50,evaluated=200,evaluated_games=50)
    output=dict(players=[dict(player_id='999001',name='SYNTHETIC PLAYER',team_id=1,prediction=pred)])
    context=dict(player_id='999001',name='SYNTHETIC PLAYER',side='home',lineup=dict(status='projected'),sample=dict(last5=dict(appearances=5)))
    suite['games']={gid:dict(identity=identity(g),scope_eligible=True,frozen=False,review=None,players=[context],
                           published_forecasts=dict(shots=output),forecasts=dict(shots=dict(publication_verified=True)))}
    def stamp(body):
        sha=fingerprint(body);return dict(body=body,sha256=sha,publication=dict(commit='b'*40,committed_at='2026-11-14T20:31:00Z',sha256=sha))
    component=stamp(dict(generated_at='2026-11-14T20:00:00Z',rows=[context]))
    model=dict(version=VERSIONS['shots'],target='shots',training_game_ids=[str(i) for i in range(50)],training_cutoff='2026-11-14T20:20:00Z')
    sha=fingerprint(model)
    forecast=stamp(dict(identity=identity(g),suite_version='nhl-model-suite-v1',channel='shots',input_sha256=component['sha256'],
        generated_at='2026-11-14T20:30:00Z',training_cutoff=model['training_cutoff'],source_head='c'*40,model_ids=dict(shots=sha),output=output))
    ledger=dict(suite_version='nhl-model-suite-v1',score_version=VERSIONS['score'],player_version=VERSIONS['shots'],models={sha:model},
                games={gid:dict(identity=identity(g),frozen=False,components=dict(players=component),forecasts=dict(shots=forecast))})
    review=dict(model_version=VERSIONS['shots'],source_fingerprint=args['checks']['source_fingerprint'],reviewed_at='2026-11-14T20:00:00Z',
                review_note='SYNTHETIC TEST ONLY',reviewed_evaluation=evaluation,evaluation_sha256=fingerprint(evaluation))
    args['states']['suite']=suite;args['ledgers']['suite']=ledger;args['reviews']['channels']['shots']=review
    return args


class Decisions(unittest.TestCase):
    def test_price_rounds_up_and_rejects_extremes(self):
        self.assertEqual(price(.64), dict(fair_odds='1.56', minimum_odds='1.69'))
        for p in (None, True, 0, 1, -1, float('nan'), float('inf')):
            with self.assertRaises(ValueError): price(p)

    def test_approved_published_output_and_preservation(self):
        args = fixture(); before = copy.deepcopy({k:v for k,v in args.items() if k!='verify'})
        out = build(**args)
        self.assertEqual(out['counts']['candidate_games'], 1)
        self.assertEqual(len(out['candidates']), 24)
        self.assertIsNone(out['joint_probabilities']);self.assertIsNone(out['confidence'])
        self.assertTrue(all(c['decision']=='Comparar manualmente' and c['priority'] is None for c in out['candidates']))
        self.assertEqual({k:v for k,v in args.items() if k!='verify'}, before)

    def test_minimum_and_checks_never_activate_without_review(self):
        args=fixture();args['reviews']['channels']={}
        self.assertEqual(build(**args)['candidates'], [])
        args=fixture();args['states']['core']['public_predictions_enabled']=False
        self.assertEqual(build(**args)['candidates'], [])
        args=fixture();args['checks']=None
        self.assertEqual(build(**args)['candidates'], [])
        args=fixture();args['reviews']['channels']['core_score']['source_fingerprint']='f'*64
        self.assertEqual(build(**args)['candidates'], [])

    def test_experimental_body_cannot_replace_published_output(self):
        args=fixture();gid=str(args['schedule']['games'][0]['id'])
        args['states']['core']['games'][gid]['published_forecast']=None
        self.assertEqual(build(**args)['candidates'], [])
        args=fixture();args['states']['core']['games'][gid]['published_forecast']['prediction']['probabilities']['home_win']=.9
        self.assertEqual(build(**args)['candidates'], [])

    def test_bad_calendars_and_pregame_cuts(self):
        for change in ('future','old','day','start','live','ppd','duplicate'):
            args=fixture()
            if change=='future':args['schedule']['updated_at']=(args['now']+timedelta(seconds=6)).isoformat()
            if change=='old':args['schedule']['updated_at']=(args['now']-timedelta(hours=4)).isoformat()
            if change=='day':args['schedule']['date']='2026-11-13'
            if change=='start':args['now']=datetime(2026,11,14,23,58,31,tzinfo=timezone.utc)
            if change=='live':args['schedule']['games'][0]['gameState']='LIVE'
            if change=='ppd':args['schedule']['games'][0]['gameScheduleState']='PPD'
            if change=='duplicate':args['schedule']['games']*=2
            self.assertEqual(build(**args)['candidates'], [], change)

    def test_identity_version_coverage_freeze_and_result_guards(self):
        for change in ('identity','version','review','frozen','result','coverage','extrapolation','state_age'):
            args=fixture();gid=str(args['schedule']['games'][0]['id']);s=args['states']['core'];e=args['ledgers']['core']['games'][gid]
            if change=='identity':s['games'][gid]['identity']['away_team_id']=99
            if change=='version':s['model_version']='different-version'
            if change=='review':e['review']='Result discrepancy'
            if change=='frozen':e['frozen']=True
            if change=='result':e['result']={'synthetic':True}
            if change=='coverage':s['games'][gid]['scope_eligible']=False
            if change=='extrapolation':s['games'][gid]['published_forecast']['prediction']['extrapolation']=['outside training']
            if change=='state_age':s['updated_at']=(args['now']-timedelta(minutes=91)).isoformat()
            self.assertEqual(build(**args)['candidates'], [], change)

    def test_git_publication_and_hashes_are_required(self):
        args=fixture();calls=[];args['verify']=lambda *a:calls.append(a)
        build(**args);self.assertEqual([c[2] for c in calls],['input','forecast'])
        for change in ('missing','late','hash','git'):
            args=fixture();gid=str(args['schedule']['games'][0]['id']);c=args['ledgers']['core']['games'][gid]['forecast']
            if change=='missing':c['publication']=None
            if change=='late':c['publication']['committed_at']='2026-11-15T00:00:00Z'
            if change=='hash':c['body']['generated_at']='2026-11-14T20:29:00Z'
            if change=='git':
                def reject(*a):raise ValueError('Git proof mismatch')
                args['verify']=reject
            self.assertEqual(build(**args)['candidates'], [], change)

    def test_lines_are_not_evaluation_games(self):
        args=fixture();e=args['states']['core']['evaluation'];e['n_games']=1
        self.assertEqual(build(**args)['candidates'], [])

    def test_player_outputs_remain_conditional_and_channel_specific(self):
        args=player_fixture();out=build(**args)
        self.assertEqual(len(out['candidates']),6)
        self.assertEqual({c['channel'] for c in out['candidates']},{'shots'})
        self.assertTrue(all(c['player_id']=='999001' and c['scope'].endswith('conditional_on_participation') for c in out['candidates']))
        args=player_fixture();gid=str(args['schedule']['games'][0]['id'])
        args['states']['suite']['games'][gid]['published_forecasts']['shots']['players'][0]['prediction']['conditional_on_participation']=False
        self.assertEqual(build(**args)['candidates'], [])
        args=player_fixture();args['states']['suite']['evaluation']['shots']['n_games']=1
        self.assertEqual(build(**args)['candidates'], [])
        args=fixture();e=args['states']['core']['evaluation'];e['brier']['model']['home_win']=.99
        self.assertEqual(build(**args)['candidates'], [])


if __name__=='__main__':unittest.main()
