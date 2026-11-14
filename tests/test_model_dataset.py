import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build_model_candidate import checked_label, checked_source, current_candidate, dataset, feature_values, instant


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.gid = '2026020310'
        self.game = dict(id=int(self.gid), season=20262027, gameType=2, gameDate='2026-11-13',
                         startTimeUTC='2026-11-14T02:00:00Z', gameState='FUT', gameScheduleState='OK',
                         neutralSite=False, homeTeam={'id':23}, awayTeam={'id':3})
        self.entry = dict(game_id=self.gid, season=20262027, game_type=2, start_time_utc=self.game['startTimeUTC'],
                          home_team_id=23, away_team_id=3, kind='recovered_inputs', result=None)
        times = dict(schema_version=1, date='2026-11-13', updated_at='2026-11-14T01:00:00Z')
        self.context = {**times, 'games': {self.gid: {side: {'team_id':tid, 'rest_days':rest,
            'form': {'reference_game_id':int(self.gid), 'reference_start_time_utc':self.game['startTimeUTC'], 'game_ids':['2026020283']}}
            for side, tid, rest in [('home',23,2), ('away',3,0)]}}}
        ids = ['2026020001','2026020002','2026020003','2026020004','2026020005']
        for side in ('away', 'home'):
            self.context['games'][self.gid][side]['form']['game_ids'] = list(ids)
        teams = {}
        for side, tid, gf, ga in [('home',23,3,2), ('away',3,2,3)]:
            period = dict(sample_games=5, sample_minutes=300.0, coverage_verified=True, game_ids=list(ids), expected_game_ids=list(ids),
                          metrics=dict(xgf_per60=gf,xga_per60=ga), totals=dict(iceTime=18000.0,xGoalsFor=gf*5,xGoalsAgainst=ga*5))
            teams[side] = dict(team_id=tid,periods={'season':period})
        self.advanced = {**times,'source':{'name':'MoneyPuck'},'situation':'5on5','time_unit':'seconds','adjustment':'unadjusted',
                         'games':{self.gid:{'game_id':self.gid,'cutoff_date':'2026-11-13','cutoff_exclusive':True,**teams}}}
        self.ref = dict(commit='a'*40,file_sha256='b'*64,committed_at='2026-11-14T01:01:00Z')
        self.entry['recovered_input_evidence'] = {'context':dict(self.ref), 'advanced':dict(self.ref)}
        self.registry = dict(games={self.gid:self.entry})

    def reader(self, commit, name):
        docs = {'context':self.context, 'advanced':self.advanced, 'schedule':{'games':[self.game]}}
        return docs[name], 'b'*64, '2026-11-14T01:01:00Z'

    def test_crossed_xg_and_real_zero_rest(self):
        x, sample = feature_values(self.entry,self.context,self.advanced)
        self.assertEqual(x,[1.0,2])
        self.assertEqual(sample['away']['rest_days'],0)

    def test_sha_mismatch_and_changed_fixture_are_rejected(self):
        bad = dict(self.ref,file_sha256='c'*64)
        with self.assertRaisesRegex(ValueError,'SHA-256'):
            checked_source(self.entry,'context',bad,self.reader)
        self.game['homeTeam']['id']=99
        with self.assertRaisesRegex(ValueError,'referencia'):
            checked_source(self.entry,'context',self.ref,self.reader)

    def test_newer_input_or_live_schedule_cannot_be_reconstructed_as_pregame(self):
        self.context['updated_at']='2026-11-14T02:01:00Z'
        self.assertEqual(len(dataset(self.registry,self.reader)['rows']),0)
        self.context['updated_at']='2026-11-14T01:00:00Z'
        self.game['gameState']='LIVE'
        self.assertEqual(len(dataset(self.registry,self.reader)['rows']),0)

    def test_partial_coverage_is_retained_as_rejection_without_mutating_source(self):
        self.advanced['games'][self.gid]['home']['periods']['season']['coverage_verified']=False
        before=copy.deepcopy(self.registry)
        built=dataset(self.registry,self.reader)
        self.assertEqual(len(built['rejected']),1)
        self.assertEqual(self.registry,before)
        self.assertIsNone(self.registry['games'][self.gid]['result'])

    def test_missing_rest_is_not_real_zero(self):
        self.context['games'][self.gid]['away']['rest_days']=None
        with self.assertRaisesRegex(ValueError,'Descanso'):
            feature_values(self.entry,self.context,self.advanced)

    def test_context_and_advanced_must_share_season_history(self):
        self.context['games'][self.gid]['away']['form']['game_ids'].pop()
        with self.assertRaisesRegex(ValueError,'historial de temporada'):
            feature_values(self.entry,self.context,self.advanced)

    def test_units_totals_and_target_window_are_checked(self):
        self.advanced['time_unit']='minutes'
        with self.assertRaises(ValueError):
            feature_values(self.entry,self.context,self.advanced)
        self.advanced['time_unit']='seconds'
        p=self.advanced['games'][self.gid]['away']['periods']['season']
        p['metrics']['xgf_per60']=100
        with self.assertRaisesRegex(ValueError,'Tasa'):
            feature_values(self.entry,self.context,self.advanced)
        p['metrics']['xgf_per60']=2
        p['game_ids'][0]=self.gid
        with self.assertRaisesRegex(ValueError,'Ventana'):
            feature_values(self.entry,self.context,self.advanced)

    def test_dataset_retains_label_availability_not_just_event_date(self):
        self.entry['result']={k:self.entry[k] for k in ('game_id','season','game_type','start_time_utc','away_team_id','home_team_id')}
        self.entry['result'].update(home_final_score=3,away_final_score=2,home_win_including_ot_so=1,finish='SO',
                                     document_updated_at='2026-11-15T12:00:00Z',committed_at='2026-11-15T12:00:00Z',observed_at='2026-11-15T12:00:01Z')
        built=dataset(self.registry,self.reader)
        self.assertEqual(built['rows'][0]['y'],1)
        self.assertEqual(built['rows'][0]['label_finish'],'SO')
        self.assertEqual(instant(built['rows'][0]['label_available_at']),instant('2026-11-15T12:00:01Z'))

    def test_labels_with_wrong_winner_are_rejected(self):
        self.entry['result']={k:self.entry[k] for k in ('game_id','season','game_type','start_time_utc','away_team_id','home_team_id')}
        self.entry['result'].update(home_final_score=2,away_final_score=3,home_win_including_ot_so=1,
                                     document_updated_at='2026-11-14T05:00:00Z',committed_at='2026-11-14T05:00:00Z')
        with self.assertRaisesRegex(ValueError,'ganador'):
            checked_label(self.entry,self.reader)

    def test_neutral_site_is_outside_initial_scope(self):
        self.game['neutralSite']=True
        self.assertEqual(len(dataset(self.registry,self.reader)['rows']),0)

    def test_no_current_predictions_for_started_games(self):
        schedule=dict(date='2026-11-13',updated_at='2026-11-14T02:10:00Z',games=[self.game])
        report=current_candidate([],schedule,instant('2026-11-14T02:10:00Z'))
        self.assertEqual(report['predictions'],[])


if __name__ == '__main__':
    unittest.main()
