"""Solo Actions: casos sintéticos; no son pronósticos ni rendimiento real."""
import copy
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import model_core_score as core
import model_score_suite as enriched
from update_core_score import advance,add_forecasts,attach_results,dataset,empty,evaluate,restore,status,temporal
from update_model_suite import stamp_component


def fixture(n=45):
    start=datetime(2026,9,1,22,tzinfo=timezone.utc);rows=[]
    for i in range(n):
        stamp=start+timedelta(days=i);h,a=[(3,2),(1,3),(4,1),(2,4),(5,3),(1,2)][i%6]
        row=dict(game_id=str(2026020001+i),season=20262027,game_type=2,start_time_utc=stamp.isoformat(),home_team_id=16,away_team_id=52,
            x_goals=dict(home=[2.5+(i%5)/10,i%3],away=[2.3+(i%4)/10,-(i%3)]),goals=dict(home=h,away=a),y=int(h>a),
            input_available_at=(stamp-timedelta(hours=2)).isoformat(),label_available_at=(stamp+timedelta(hours=3)).isoformat(),
            samples=dict(home=dict(games=20,minutes=900.,rest_days=2),away=dict(games=20,minutes=910.,rest_days=1)),
            sources={'synthetic_test_only':True},goals_definition=core.SCOPE)
        rows.append(core.row_from_goals(row))
    return rows


def target():
    now=datetime(2026,11,14,15,tzinfo=timezone.utc);row=fixture(1)[0]
    row.update(game_id='2026020999',start_time_utc='2026-11-14T20:30:00+00:00',goals=None,y=None,label_available_at=None,input_available_at='2026-11-14T13:00:00+00:00')
    game=dict(id=int(row['game_id']),season=row['season'],gameType=2,startTimeUTC=row['start_time_utc'],gameState='FUT',neutralSite=False,
              homeTeam=dict(id=row['home_team_id']),awayTeam=dict(id=row['away_team_id']))
    registry=dict(games={row['game_id']:{**{k:row[k] for k in ('game_id','season','game_type','start_time_utc','home_team_id','away_team_id')},'result':None}})
    return now,row,game,registry,dict(date='2026-11-14',updated_at=now.isoformat(),games=[game])


class CoreTests(unittest.TestCase):
    def test_core_needs_no_lineups_goalies_or_player_metrics(self):
        rows=fixture();models=core.fit(rows);p=core.forecast(models,rows[0])
        self.assertEqual(models['model']['features'],list(core.FEATURES));self.assertEqual(models['model']['version'],core.VERSION)
        self.assertEqual(models['model']['training_games'],45);self.assertEqual(len(p['prediction']['probabilities']),14)
        self.assertEqual(set(p['refs']),{'constant','xg_only'});self.assertIsNone(p['prediction']['confidence'])
        self.assertEqual(enriched.FEATURES[2],'opponent_gsax60_5v5')
        with self.assertRaisesRegex(ValueError,'40'):core.fit(rows[:39])

    def test_inputs_are_captured_even_when_cannot_fit_and_no_postgame_backfill(self):
        now,row,g,r,s=target();l=advance(empty(),r,s,[row],{},now,'a'*40)
        self.assertIsNotNone(l['games'][row['game_id']]['features']);add_forecasts(l,fixture(25)+[row],s,now)
        self.assertIsNone(l['games'][row['game_id']]['forecast']);self.assertEqual(l['latest_training'][str(row['season'])],25)
        late=advance(empty(),r,s,[row],{},now+timedelta(hours=8),'b'*40);self.assertEqual(late['games'],{})

    def test_first_forecast_and_original_feature_body_are_preserved(self):
        now,row,g,r,s=target();l=advance(empty(),r,s,[row],{},now,'a'*40);add_forecasts(l,fixture()+[row],s,now+timedelta(seconds=1))
        e=l['games'][row['game_id']];original=copy.deepcopy(e);restore(e,l['models'])
        row['score_x']['home'][0]+=1
        later=advance(l,r,s,[row],{},now+timedelta(minutes=15),'b'*40);add_forecasts(later,fixture()+[row],s,now+timedelta(minutes=15))
        self.assertEqual(later['games'][row['game_id']]['features'],original['features'])
        self.assertEqual(later['games'][row['game_id']]['forecast'],original['forecast'])
        e['forecast']['body']['output']['prediction']['means']['total']+=1
        with self.assertRaises(ValueError):restore(e,l['models'])

    def test_published_frozen_forecast_only_scored_once_and_original_input_used(self):
        now,row,g,r,s=target();l=advance(empty(),r,s,[row],{},now,'a'*40);add_forecasts(l,fixture()+[row],s,now+timedelta(seconds=1))
        e=l['games'][row['game_id']]
        for kind in ('features','forecast'):
            c=e[kind];c['publication']=dict(commit='c'*40,committed_at='2026-11-14T15:02:00+00:00',sha256=c['sha256'])
        e['frozen']=True;e['result']=dict(goals=dict(home=3,away=2),available_at='2026-11-15T01:00:00+00:00',label_sha256='d'*64)
        report=evaluate(l);self.assertEqual(report['evaluation']['n_games'],1);self.assertEqual(len(report['observations']),1);self.assertIsNone(report['evaluation']['brier'])
        # No se usan las variables revisadas después del primer pronóstico.
        revised=copy.deepcopy(row);revised['score_x']['home'][0]+=2
        built=dataset([revised],l);self.assertEqual(built[0]['score_x'],e['features']['body']['row']['score_x'])
        e['forecast']['publication']['committed_at']='2026-11-14T21:00:00+00:00';self.assertEqual(evaluate(l)['evaluation']['n_games'],0)

    def test_temporal_simulation_is_separate_and_below_threshold_metrics_stay_missing(self):
        report=temporal(fixture(5));self.assertEqual(report['kind'],'retrospective_temporal_simulation_only')
        self.assertEqual(report['evaluation']['n_games'],0);self.assertIsNone(report['evaluation']['mae'])

    def test_experimental_markets_use_verified_pre_game_output(self):
        now,row,g,r,s=target();ledger=advance(empty(),r,s,[row],{},now,'a'*40)
        add_forecasts(ledger,fixture()+[row],s,now+timedelta(seconds=1))
        gid=row['game_id'];entry=ledger['games'][gid]

        def market_state():
            state,_=status(ledger,[],s,now+timedelta(minutes=15),{},None)
            self.assertFalse(state['public_predictions_enabled'])
            self.assertIsNone(state['games'][gid]['published_forecast'])
            game_state=state['games'][gid]
            return game_state['experimental_market_probabilities'],game_state['experimental_goal_means']

        self.assertEqual(market_state(),(None,None))
        for kind in ('features','forecast'):
            item=entry[kind]
            item['publication']=dict(commit='c'*40,committed_at='2026-11-14T15:02:00+00:00',sha256=item['sha256'])
        prediction=entry['forecast']['body']['output']['prediction']
        self.assertEqual(market_state(),(prediction['probabilities'],prediction['means']))
        with self.subTest('encuentro aplazado'):
            g['gameScheduleState']='PPD'
            self.assertEqual(market_state(),(None,None))
            del g['gameScheduleState']
        with self.subTest('pronóstico en revisión'):
            entry['review']='Cambio de identidad'
            self.assertEqual(market_state(),(None,None))
            del entry['review']
        with self.subTest('publicación posterior al inicio'):
            entry['forecast']['publication']['committed_at']='2026-11-14T21:00:00+00:00'
            self.assertEqual(market_state(),(None,None))

    def test_fixture_change_and_early_live_require_review(self):
        now,row,g,r,s=target();l=advance(empty(),r,s,[row],{},now,'a'*40)
        g['gameState']='LIVE';later=advance(l,r,s,[row],{},now+timedelta(minutes=1),'b'*40)
        self.assertTrue(later['games'][row['game_id']]['frozen']);self.assertIn('Inicio',later['games'][row['game_id']]['review'])

    def test_result_appearing_before_start_never_opens_a_new_forecast(self):
        now,row,g,r,s=target();l=advance(empty(),r,s,[row],{},now,'a'*40)
        r['games'][row['game_id']]['result']={'synthetic_invalid_future_result':True}
        later=advance(l,r,s,[row],{},now+timedelta(minutes=1),'b'*40);add_forecasts(later,fixture()+[row],s,now+timedelta(minutes=1))
        self.assertIsNone(later['games'][row['game_id']]['forecast']);self.assertTrue(later['games'][row['game_id']]['frozen'])


if __name__=='__main__':unittest.main()
