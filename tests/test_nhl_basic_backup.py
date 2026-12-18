import copy
from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from update_nhl_basic_backup import build, sample

GID = '2026020551'
TARGET = '2026020560'
TEAM = {'id':16,'abbrev':'CHI'}
RIVAL = {'id':9,'abbrev':'OTT'}
PAST = '2026-12-17'
NOW = datetime(2026,12,18,15,0,tzinfo=timezone.utc)
START = '2026-12-18T18:00:00Z'

def box():
    skater = dict(playerId=1, name={'default':'A'}, toi='06:25', goals=1, assists=2, points=3, sog=4)
    defense = dict(skater, playerId=2)
    goalie = dict(playerId=3,name={'default':'G'},toi='60:00',saves=28,shotsAgainst=30,goalsAgainst=2)
    unused = dict(goalie,playerId=4,toi='00:00',saves=0,shotsAgainst=0,goalsAgainst=0)
    rows = dict(forwards=[skater], defense=[defense], goalies=[goalie,unused])
    return dict(id=int(GID),gameState='OFF',gameType=2,gameDate=PAST,
                startTimeUTC='2026-12-18T00:00Z',awayTeam=TEAM,homeTeam=RIVAL,
                playerByGameStats={'awayTeam':rows,'homeTeam':copy.deepcopy(rows)})

def documents():
    game = dict(id=int(TARGET),gameType=2,awayTeam=TEAM,homeTeam=RIVAL,startTimeUTC=START)
    form = dict(reference_game_id=int(TARGET),reference_start_time_utc=START,
                recent_games=[{'id':int(GID),'date':PAST}],game_ids=[int(GID)])
    return ({'date':'2026-12-18','games':[game]},
            {'date':'2026-12-18','games':{TARGET:{
                'away':dict(team_id=16,abbrev='CHI',form=copy.deepcopy(form)),
                'home':dict(team_id=9,abbrev='OTT',form=copy.deepcopy(form))}}})

class BackupTest(unittest.TestCase):
    def test_coverage_counts_only_actual_appearances(self):
        d,c=documents()
        out=build(d,c,lambda _:box(),clock=lambda:NOW)
        a=out['games'][TARGET]['away']
        self.assertEqual(a['verified_games'],[GID])
        self.assertEqual(len(a['players']),3)
        self.assertEqual(a['players'][0]['seconds'],385)
        self.assertEqual(a['players'][-1]['saves'],28)

    def test_nonfinal_and_wrong_id_do_not_become_zero(self):
        d,c=documents()
        for overrides in (dict(gameState='LIVE'),dict(id=2026020001),dict(gameDate='2026-12-18')):
            out=build(d,c,lambda _:dict(box(),**overrides),clock=lambda:NOW)
            self.assertEqual(out['games'][TARGET]['away']['verified_games'],[])
            self.assertEqual(out['games'][TARGET]['away']['players'],[])

    def test_rejects_stale_context(self):
        d,c=documents()
        c['date']=PAST
        with self.assertRaises(ValueError):build(d,c,lambda _:box(),clock=lambda:NOW)

    def test_does_not_add_snapshot_if_started_during_collection(self):
        d,c=documents()
        tick=iter((NOW,NOW,datetime(2026,12,18,18,0,tzinfo=timezone.utc)))
        self.assertEqual(build(d,c,lambda _:box(),clock=lambda:next(tick))['games'],{})

    def test_does_not_guess_missing_field(self):
        x=box()
        del x['playerByGameStats']['awayTeam']['goalies'][0]['saves']
        with self.assertRaises(KeyError):sample(x,GID,TEAM,PAST,NOW)

if __name__ == '__main__':
    unittest.main()
