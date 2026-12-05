"""Casos sintéticos exclusivamente para Actions; no son resultados del modelo."""
import copy
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
from scipy.stats import poisson

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import model_score_suite as score
import model_player_suite as player
from model_goals import fingerprint
from model_suite_inputs import official_player,selected_lineup,pp_input,read_source,winner_lineup,goalie_values
from model_suite_metrics import aggregate
from model_suite_results import parse_boxscore,collect,VERSION as RESULTS_VERSION
from model_suite_checks import activation,eligibility,comparative_guard
from build_goals_candidate import registry_label_publications
from update_model_suite import empty,stamp_component,valid_publication,refresh_features,before,fit_models,add_forecasts,restore_forecast,evaluate,data_rows,temporal_evaluation


def identity(gid='2026020001',start='2026-11-14T20:30:00+00:00'):
    return dict(game_id=gid,season=20262027,game_type=2,start_time_utc=start,home_team_id=16,away_team_id=52)


def game(gid='2026020001',start='2026-11-14T20:30:00+00:00'):
    return dict(id=int(gid),season=20262027,gameType=2,startTimeUTC=start,gameState='FUT',neutralSite=False,homeTeam=dict(id=16),awayTeam=dict(id=52))


def score_rows(n=60):
    rows=[];start=datetime(2026,9,1,22,tzinfo=timezone.utc)
    for j in range(n):
        stamp=start+timedelta(days=j);h,a=[(3,2),(1,3),(4,1),(2,4),(5,3),(1,2)][j%6]
        rows.append({**identity(str(2026020001+j),stamp.isoformat()),'score_x':dict(home=[2.5+(j%5)/10,j%3,.1,.4,.01],away=[2.3+(j%4)/10,-j%3,-.1,.5,-.01]),
            'goals':dict(home=h,away=a),'input_available_at':(stamp-timedelta(hours=2)).isoformat(),'label_available_at':(stamp+timedelta(hours=3)).isoformat(),
            'sources':{'synthetic_only':True}})
    return rows


def player_rows(n=20):
    return [{**r,'player_id':str(100+p),'name':'Synthetic '+str(p),'team_id':16,'rates':dict(shots=8.+p,goals=1.+p/10,assists=1.2,points=2.2+p/10),
        'expected_minutes':15.+p,'opponent_sog_against60_5v5':27.+j%4,'actual':dict(shots=(j+p)%5,goals=int((j+p)%3==0),assists=int((j+p)%4==0),points=int((j+p)%3==0)+int((j+p)%4==0))}
        for j,r in enumerate(score_rows(n)) for p in range(5)]


def publication(c,stamp='2026-11-14T15:00:00+00:00'):
    c['publication']=dict(commit='a'*40,committed_at=stamp,sha256=c['sha256']);return c


class ScoreTests(unittest.TestCase):
    def test_distribution_symmetry_complements_and_final_score_definitions(self):
        d=score.distribution(3.,3.);p=d['probabilities']
        self.assertAlmostEqual(p['home_win'],.5,places=10)
        self.assertAlmostEqual(p['home_minus_1_5']+p['away_plus_1_5'],1.,places=10)
        self.assertAlmostEqual(p['home_plus_1_5']+p['away_minus_1_5'],1.,places=10)
        self.assertGreaterEqual(p['total_over_4_5'],p['total_over_5_5']);self.assertLessEqual(d['tail_error_bound'],1e-10)
        self.assertEqual(score.observed(dict(home=3,away=2))['home_minus_1_5'],0)
        self.assertEqual(score.observed(dict(home=3,away=2))['total_over_4_5'],1)
        self.assertEqual(score.observed(dict(home=1,away=0))['total_over_4_5'],0)

    def test_conditional_means_match_explicit_sum_without_ties(self):
        h,a=2.1,3.7;norm,mh,ma=score.moments(h,a);indices=np.arange(100)
        grid=np.outer(poisson.pmf(indices,h),poisson.pmf(indices,a));np.fill_diagonal(grid,0.)
        self.assertAlmostEqual(float(grid.sum()),norm,places=12)
        self.assertAlmostEqual(float((grid*indices[:,None]).sum())/norm,mh,places=12)
        self.assertAlmostEqual(float((grid*indices[None,:]).sum())/norm,ma,places=12)

    def test_likelihood_gradient_includes_no_tie_normalizer(self):
        xh=np.array([[1.,.2],[1.,-.5],[1.,.9]]);xa=np.array([[1.,-.1],[1.,.7],[1.,-.6]])
        home=np.array([3,1,4]);away=np.array([1,2,2]);theta=np.array([.8,.1,1.,-.2]);_,gradient=score.objective(theta,xh,xa,home,away)
        for j in range(4):
            left=theta.copy();right=theta.copy();left[j]-=1e-6;right[j]+=1e-6
            numerical=(score.objective(right,xh,xa,home,away)[0]-score.objective(left,xh,xa,home,away)[0])/2e-6
            self.assertAlmostEqual(gradient[j],numerical,places=6)

    def test_fit_and_restore_are_finite_and_minimum_is_not_validation(self):
        rows=score_rows();m=score.fit(rows);p=score.predict(m,rows[0]['score_x'])
        self.assertEqual(m['training_games'],60);self.assertIsNone(p['confidence'])
        self.assertEqual(len(m['features']),5);self.assertEqual(set(p['probabilities']),set(score.MARKETS))
        with self.assertRaises(ValueError):score.fit(rows[:59])
        with self.assertRaises(ValueError):score.fit(rows+[rows[0]])
        bad=copy.deepcopy(rows);bad[0]['goals']['home']=bad[0]['goals']['away']
        with self.assertRaises(ValueError):score.fit(bad)

    def test_invalid_missing_and_extreme_rates_are_not_clipped(self):
        for h,a in [(0,3),(None,2),(True,2),(float('nan'),2),(31,3)]:
            with self.assertRaises((ValueError,TypeError)):score.distribution(h,a)


class PlayerTests(unittest.TestCase):
    def test_zero_is_valid_but_missing_is_not_zero(self):
        z=player.count_distribution(0,[.5,1.5]);self.assertEqual(z['probabilities'],{'0.5':0.,'1.5':0.})
        with self.assertRaises(ValueError):player.count_distribution(None,[.5])

    def test_minutes_sensitivity_uses_exposure_not_historical_prop_frequency(self):
        rows=player_rows();m=player.fit(rows,'shots');p=player.predict(m,rows[0]);alt=player.predict(m,rows[0],rows[0]['expected_minutes']+2)
        self.assertAlmostEqual(alt['mean']/p['mean'],(rows[0]['expected_minutes']+2)/rows[0]['expected_minutes'])
        self.assertIsNone(p['confidence']);self.assertTrue(p['conditional_on_participation'])
        self.assertEqual(m['training_games'],20);self.assertEqual(m['training_appearances'],100)
        with self.assertRaises(ValueError):player.fit(rows[:79],'shots')

    def test_individual_official_coverage_survives_missing_advanced_metrics(self):
        def window(n):return dict(sample_appearances=n,game_ids=list(range(n)),expected_game_ids=list(range(n)),coverage_verified=False,
            totals=dict(seconds=1200*n,shots=n,goals=0,assists=0,points=0,ixg=None),available_games_by_field=dict(seconds=n,shots=n,goals=n,assists=n,points=n,ixg=0))
        p=dict(player_id='1',name='Synthetic',position='C',periods=dict(season=dict(situations=dict(general=window(10))),last5=dict(situations=dict(general=window(5)))))
        row=official_player(p,'2026020001');self.assertEqual(row['rates']['goals'],0);self.assertEqual(row['sample']['season']['appearances'],10)
        p['periods']['season']['situations']['general']['available_games_by_field']['shots']=9
        self.assertNotIn('shots',official_player(p,'2026020001')['rates'])

    def test_points_mean_is_sum_of_goals_and_assists_on_same_training_rows(self):
        rows=player_rows();models={k:player.fit(rows,k) for k in ('goals','assists','points')}
        predictions={k:player.predict(m,rows[0]) for k,m in models.items()}
        self.assertAlmostEqual(predictions['points']['mean'],predictions['goals']['mean']+predictions['assists']['mean'])
        self.assertIn('independent',models['points']['configuration']['distribution'])

    def test_two_projections_are_not_confirmed_and_injury_absence_not_availability(self):
        s=dict(lineup_status='projected',groups=[dict(group='f1',status='projected',players=[dict(player_id='1',identity_status='matched')])],injuries=[])
        ids,groups,listed=selected_lineup(s);self.assertEqual(ids,['1']);self.assertEqual(groups['1']['status'],'projected');self.assertEqual(listed,{})
        s['groups'][0]['players']*=2
        with self.assertRaises(ValueError):selected_lineup(s)


class WinnerInputTests(unittest.TestCase):
    def test_partial_lineup_uses_only_supported_slots_and_matched_counts(self):
        groups=[];roster={}
        for unit in ('f1','f2','f3','f4','d1','d2','d3'):
            players=[]
            for _ in range(3 if unit[0]=='f' else 2):
                pid=str(len(roster)+1)
                roster[pid]=dict(player_id=pid,expected_minutes=15,position=unit[0].upper(),rates={'points':2})
                players.append(dict(player_id=pid,identity_status='matched'))
            groups.append(dict(group=unit,status='projected',players=players))
        side=dict(lineup_status='disputed',groups=groups,injuries=[])
        groups[3]['status']='disputed'
        out=winner_lineup(side,roster)
        self.assertEqual(out['verified_slots'],15)
        self.assertEqual(len(out['baseline_player_ids']),15)
        self.assertEqual(out['excluded_units'],['f4'])
        self.assertEqual(out['lineup_points_change'],0.)
        side['injuries']=[dict(player_id='1',status='out')]
        with self.assertRaisesRegex(ValueError,'14/18'):winner_lineup(side,roster)

    def test_shots_only_difference_does_not_change_verified_gsax(self):
        ids=['7','8','9']
        d=dict(sample_games=3,game_ids=ids,expected_game_ids=ids,coverage_verified=True,
               counter_agreement=False,counter_mismatches={'7':['ongoal']},
               situations={'5on5':dict(coverage_verified=True,sample_minutes=180,
                   totals=dict(xGoals=9,goals=6,icetime=10800),metrics=dict(gsax_per60=1.))})
        side=dict(goalies={'1':dict(name='A',periods={'season':d})})
        self.assertEqual(goalie_values(side,'10'),{})
        self.assertEqual(goalie_values(side,'10',winner=True)['1']['gsax60'],1.)
        d['counter_mismatches']['7']=['goals']
        self.assertEqual(goalie_values(side,'10',winner=True),{})


class ResultsTests(unittest.TestCase):
    def box(self,finish='SO'):
        g=game();g.update(gameState='OFF',periodDescriptor=dict(periodType=finish))
        g['homeTeam'].update(score=2,sog=3);g['awayTeam'].update(score=1,sog=2)
        g['playerByGameStats']={s+'Team':dict(forwards=[dict(playerId=p,toi='12:00',goals=goals,assists=0,sog=sog)],defense=[]) for s,p,goals,sog in [('home',1,1 if finish=='SO' else 2,3),('away',2,1,2)]}
        e={**identity(),'result':dict(home_final_score=2,away_final_score=1,finish=finish)}
        return g,e

    def test_shootout_one_awarded_goal_never_added_to_player(self):
        g,e=self.box();r=parse_boxscore(g,e,'2026-11-15T01:00:00+00:00')
        self.assertEqual(r['players']['1']['counts']['goals'],1);self.assertEqual(r['team_sums']['home']['goals'],1)

    def test_overtime_counts_and_dnp_is_not_a_zero(self):
        g,e=self.box('OT');g['playerByGameStats']['homeTeam']['defense']=[dict(playerId=3,toi='00:00',goals=0,assists=0,sog=0)]
        r=parse_boxscore(g,e,'2026-11-15T01:00:00+00:00');self.assertEqual(r['players']['1']['counts']['goals'],2)
        self.assertIsNone(r['players']['3']['counts']);self.assertFalse(r['players']['3']['participated'])

    def test_source_discrepancies_are_not_repaired_by_dropping_a_player(self):
        g,e=self.box();g['homeTeam']['sog']=4
        with self.assertRaisesRegex(ValueError,'Suma individual'):parse_boxscore(g,e,'2026-11-15T01:00:00+00:00')
        g,e=self.box();g['playerByGameStats']['awayTeam']['forwards'][0].pop('sog')
        with self.assertRaises(ValueError):parse_boxscore(g,e,'2026-11-15T01:00:00+00:00')


class TemporalAndLedgerTests(unittest.TestCase):
    def test_result_publication_is_not_truncated_after_1000_updates(self):
        label=dict(synthetic_only=True,observed_at='2026-11-15T11:59:00+00:00');gid='2099999999';registry=dict(games={gid:dict(result=label)})
        document=dict(updated_at='2026-11-15T12:00:00+00:00',games=registry['games'])
        with patch('build_goals_candidate.git',return_value=(('a'*40+'\n')*1005).encode()),patch('build_goals_candidate.read_git',return_value=(document,'b'*64,'2026-11-15T12:01:00+00:00')):
            result=registry_label_publications(registry)
        self.assertIn(gid,result);self.assertEqual(result[gid]['label_sha256'],fingerprint(label))

    def test_review_does_not_activate_without_sample_or_when_references_are_better(self):
        e=dict(n_observations=0,n_games=0,n_dates=0,brier=None,mae=None,calibration=None,interval_coverage=None)
        self.assertFalse(eligibility(e,'score'))
        e.update(n_observations=50,n_games=50,n_dates=10,brier=dict(model=dict(win=.3),constant=dict(win=.25)),mae=dict(model=dict(total=1),constant=dict(total=1)),calibration={},interval_coverage={})
        self.assertTrue(eligibility(e,'score'));self.assertFalse(comparative_guard(e))
        state=dict(score_version=score.VERSION,player_version=player.VERSION,review_cases=0,label_errors=0,evaluation=dict(score=e))
        reviews=dict(channels=dict(score=dict(source_fingerprint='a'*64,model_version=score.VERSION)))
        enabled,reasons=activation(state,reviews,dict(source_fingerprint='a'*64));self.assertEqual(enabled,[]);self.assertIn('score',reasons)
        e['brier']['model']['win']=.2
        self.assertEqual(activation(state,reviews,dict(source_fingerprint='a'*64))[0],['score'])
        self.assertEqual(activation(state,reviews,dict(source_fingerprint='b'*64))[0],[])

    def test_temporal_cut_excludes_same_day_and_late_labels(self):
        rows=score_rows(5);cut=datetime(2026,9,4,20,tzinfo=timezone.utc)
        rows[0]['label_available_at']='2026-09-05T10:00:00+00:00'
        got=before(rows,cut,20262027,'2026-09-04');self.assertEqual({r['game_id'] for r in got},{rows[1]['game_id'],rows[2]['game_id']})

    def test_first_component_immutable_without_fit_and_no_postgame_backfill(self):
        g=game();now=datetime(2026,11,14,15,tzinfo=timezone.utc);registry=dict(games={str(g['id']):{**identity(),'result':None}})
        schedule=dict(date='2026-11-14',updated_at=now.isoformat(),games=[g]);capture=dict(score=dict(synthetic_only=True),players=[],issues={},player_issues=[])
        extractor=lambda *args:copy.deepcopy(capture)
        first=refresh_features(empty(),registry,schedule,now,extractor);body=copy.deepcopy(first['games'][str(g['id'])]['components']['score'])
        capture['score']['synthetic_only']='changed'
        second=refresh_features(first,registry,schedule,now+timedelta(minutes=1),extractor)
        self.assertEqual(second['games'][str(g['id'])]['components']['score'],body)
        late=refresh_features(empty(),registry,schedule,now+timedelta(hours=8),extractor)
        self.assertEqual(late['games'],{})

    def test_late_publication_or_changed_body_is_rejected(self):
        c=stamp_component(dict(generated_at='2026-11-14T15:00:00+00:00'));publication(c)
        self.assertTrue(valid_publication(c,identity()['start_time_utc']))
        c['publication']['committed_at']='2026-11-14T21:00:00+00:00';self.assertFalse(valid_publication(c,identity()['start_time_utc']))
        publication(c);c['body']['tampered']=True;self.assertFalse(valid_publication(c))

    def test_new_ledger_preserves_original_and_restores_predictions(self):
        rows=score_rows();now=datetime(2026,11,14,15,tzinfo=timezone.utc);g=game('2026020999');ref=identity('2026020999')
        row={**ref,'score_x':rows[0]['score_x'],'scenarios':{},'input_available_at':'2026-11-14T13:00:00+00:00'}
        ledger=empty();ledger['schedule_current']=True;ledger['games'][ref['game_id']]=dict(identity=ref,components=dict(score=stamp_component(dict(generated_at='2026-11-14T14:00:00+00:00',rows=row))),forecasts={},frozen=False)
        original=copy.deepcopy(ledger)
        out=add_forecasts(ledger,dict(scores=rows,players=[]),dict(games=[g]),now,'b'*40)
        e=out['games'][ref['game_id']];self.assertIn('score',e['forecasts']);body=e['forecasts']['score']['body']
        restore_forecast(out,e,'score',body)
        first=copy.deepcopy(e['forecasts']['score'])
        out=add_forecasts(out,dict(scores=rows,players=[]),dict(games=[g]),now+timedelta(minutes=15),'c'*40)
        self.assertEqual(out['games'][ref['game_id']]['forecasts']['score'],first)
        self.assertEqual(e['components'],original['games'][ref['game_id']]['components'])
        bad=copy.deepcopy(body);bad['output']['prediction']['means']['total']+=1
        with self.assertRaisesRegex(ValueError,'reproduce'):restore_forecast(out,e,'score',bad)

    def test_no_predictions_or_metrics_before_minimum(self):
        m,i,n=fit_models(score_rows(25),[],datetime(2026,11,14,15,tzinfo=timezone.utc),20262027,'2026-11-14')
        self.assertEqual(m,{});self.assertIn('score',i)
        report=temporal_evaluation(dict(scores=score_rows(5),players=[]));self.assertEqual(report['kind'],'retrospective_temporal_simulation_from_frozen_verified_inputs')
        self.assertIsNone(report['channels']['score']['brier'])

    def test_metrics_unique_games_calibration_and_interval_coverage(self):
        def obs(i):return dict(game_id=str(i),target_day='2026-10-'+str(i%10+1).zfill(2),
            prediction=dict(probabilities={'event':.5},means={'shots':2.},intervals={'shots':dict(lower=0,upper=4,nominal_mass=.9)}),
            refs=dict(constant=dict(probabilities={'event':.5},means={'shots':2.})),truth={'event':i%2},values={'shots':2})
        pending=aggregate([obs(0)]*200,True);self.assertIsNone(pending['brier']);self.assertEqual(pending['n_games'],1)
        done=aggregate([obs(i) for i in range(50)]);self.assertEqual(done['brier']['model']['event'],.25)
        self.assertEqual(done['mae']['model']['shots'],0.);self.assertEqual(done['interval_coverage']['shots']['observed'],1.)
        self.assertEqual(sum(b['n'] for b in done['calibration']['event']),50)
        self.assertIsNone(aggregate([obs(i) for i in range(49)])['brier'])


if __name__=='__main__':unittest.main()
