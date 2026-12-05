import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from model_winner_ablation import FEATURES, VERSION, compare, fit, project, report

class WinnerAblationTests(unittest.TestCase):
    def test_exact_nested_features_ignore_rest_and_pp(self):
        row={'score_x': {'home':[1,2,3,4,5], 'away':[6,7,8,9,10]}}
        self.assertEqual(project(row, FEATURES['xg'])['score_x']['home'],[1])
        self.assertEqual(project(row, FEATURES['xg_lineups'])['score_x']['home'],[1,5])
        self.assertEqual(project(row, FEATURES['xg_lineups_goalies'])['score_x']['away'],[6,10,8])
        engine=SimpleNamespace(FEATURES=['xg','rest','goalie','pp','lineup'],fit=Mock(return_value={}))
        fit([row], engine)
        self.assertEqual([c.kwargs['features'] for c in engine.fit.call_args_list],
                         [['xg'],['xg','lineup'],['xg','lineup','goalie']])

    def test_paired_brier_and_small_sample(self):
        obs=[{'date':'2026-12-05','probabilities':dict(xg=.6,xg_lineups=.7,xg_lineups_goalies=.8,coin_flip=.5),'home_win':1}]
        result=report(obs,{}, {}, {})
        self.assertAlmostEqual(result['overall']['brier']['xg_lineups_goalies'],.04)
        self.assertAlmostEqual(result['overall']['brier']['coin_flip'],.25)
        self.assertFalse(result['review_threshold_met'])

    def test_immutable_forecast_and_publication_gate(self):
        now=datetime(2026,12,5,20,tzinfo=timezone.utc); start=(now+timedelta(hours=1)).isoformat()
        ident={'start_time_utc':start,'season':'20262027'}
        row={'score_x':{'home':[1,2,3,4,5],'away':[1,2,3,4,5]}}
        source={'sha256':'input','body':{'rows':row},'publication':{'committed_at':(now-timedelta(minutes=5)).isoformat()}}
        entry={'identity':ident,'components':{'winner_inputs':source},'frozen':False}
        ledger={'games':{'1':entry},'schedule_current':True}
        rows={'scores':[],'winner_inputs':[]}
        schedule={'games':[{'id':1,'gameState':'PRE'}]}
        engine=SimpleNamespace(FEATURES=list('ABCDE'),fit=Mock(return_value={'training_sha256':'hash'}),
                               predict=Mock(return_value={'probabilities':{'home_win':.6}}))
        def run(at, capture_at=None):
            return compare(ledger,rows,schedule,at,'head',instant=datetime.fromisoformat,
                           day=lambda x:x[:10],before=lambda *a:[],
                           stamp=lambda body:{'body':body,'publication':None},
                           valid_publication=lambda c,start:bool(c.get('publication')) and c['publication']['committed_at']<start,
                           engine=engine,capture_at=capture_at)
        source['publication']=None
        source['body']['generated_at']=now.isoformat()
        row['input_available_at']=(now-timedelta(minutes=1)).isoformat()
        self.assertEqual(run(now)['coverage'].get('forecast_registered',0),0)
        self.assertEqual(run(now, capture_at=now)['coverage']['forecast_registered'],1)
        first=entry['experiments'][VERSION]
        self.assertIs(first,entry['experiments'][VERSION])
        self.assertEqual(run(now+timedelta(minutes=2))['overall']['games'],0)
        self.assertEqual(engine.fit.call_count,3)
        entry['frozen']=True
        rows['winner_inputs'].append({'game_id':'1','goals':{'home':4,'away':2}})
        self.assertEqual(run(now+timedelta(hours=2))['overall']['games'],0)
        first['publication']={'committed_at':(now+timedelta(minutes=2)).isoformat()}
        self.assertEqual(run(now+timedelta(hours=2))['overall']['games'],0)
        source['publication']=dict(first['publication'])
        self.assertEqual(run(now+timedelta(hours=2))['overall']['games'],1)
        self.assertIs(first,entry['experiments'][VERSION])

if __name__=='__main__':
    unittest.main()
