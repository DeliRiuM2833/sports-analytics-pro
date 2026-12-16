import datetime as dt
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'update_tenis_context', ROOT / 'scripts' / 'update_tenis_context.py')
tenis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tenis)


def rankings_payload():
    ranks = []
    for i in range(1, 151):
        ranks.append({
            'current': i, 'previous': i, 'points': 1000 - i, 'trend': '-',
            'athlete': {
                'id': str(1000 + i), 'displayName': f'Jugador {i}',
                'age': 25, 'citizenshipCountry': 'Spain',
                'headshot': ('https://a.espncdn.com/i/headshots/tennis/'
                             f'players/full/{1000 + i}.png') if i <= 50 else None,
            },
        })
    return {'rankings': [{'name': 'ATP', 'ranks': ranks}]}


def competitor(pid, name, home, seed=None, winner=False, sets=None):
    return {
        'id': pid, 'homeAway': home, 'winner': winner,
        'curatedRank': {'current': seed} if seed else None,
        'athlete': {
            'displayName': name, 'shortName': name,
            'flag': {'href': 'https://a.espncdn.com/i/teamlogos/countries/500/esp.png',
                     'alt': 'Spain'},
        },
        'linescores': sets or [],
    }


def scoreboard_payload(tournament='Australian Open'):
    return {'events': [{
        'id': '154-2027', 'name': tournament,
        'date': '2027-01-17T05:00Z', 'endDate': '2027-02-01T04:59Z',
        'venue': {'displayName': 'Melbourne Park, Australia'},
        'major': True,
        'groupings': [
            {'grouping': {'displayName': "Men's Singles"}, 'competitions': [{
                'id': '9001', 'date': '2027-01-28T08:30Z',
                'startDate': '2027-01-28T08:30Z', 'timeValid': True,
                'round': {'displayName': 'Semifinal'},
                'status': {'type': {'name': 'STATUS_SCHEDULED', 'state': 'pre',
                                    'completed': False, 'detail': 'Scheduled'}},
                'venue': {'fullName': 'Melbourne, Australia',
                          'court': 'Rod Laver Arena'},
                'format': {'regulation': {'periods': 5}},
                'competitors': [
                    competitor('1002', 'Jugador 2', 'away', seed=2),
                    competitor('1001', 'Jugador 1', 'home', seed=1),
                ],
            }]},
            {'grouping': {'displayName': "Men's Singles"}, 'competitions': [{
                'id': '9003', 'competitors': [
                    competitor('-3', 'TBD', 'home'),
                    competitor('-4', 'TBD', 'away')],
            }]},
            {'grouping': {'displayName': "Men's Doubles"}, 'competitions': [{
                'id': '9002', 'competitors': [],
            }]},
        ],
    }]}


class TenisContextTest(unittest.TestCase):
    def fake_fetch(self, tournament='Australian Open'):
        def fetch(path):
            if path.endswith('/rankings'):
                return rankings_payload()
            return scoreboard_payload(tournament)
        return fetch

    def test_surface_known_and_unknown(self):
        self.assertEqual(tenis.surface_for('Australian Open')['type'], 'dura')
        self.assertEqual(tenis.surface_for('Roland Garros')['type'], 'arcilla')
        self.assertTrue(tenis.surface_for('Rolex Paris Masters')['indoor'])
        limoges = tenis.surface_for('Open BLS de Limoges')
        self.assertEqual(limoges['type'], 'dura')
        self.assertTrue(limoges['indoor'])
        self.assertIsNone(tenis.surface_for('Torneo Inventado de Prueba'))

    def test_collect_crosses_ranking_photo_and_seed(self):
        data = tenis.collect(dt.date(2027, 1, 28), fetch=self.fake_fetch())
        tenis.verify(data)
        atp = data['tours']['atp']
        self.assertEqual(len(atp['matches']), 1)
        self.assertEqual(atp['coverage']['doubles_excluded'], 1)
        self.assertEqual(atp['coverage']['tbd_excluded'], 1)
        match = atp['matches'][0]
        self.assertEqual(match['round'], 'Semifinal')
        self.assertEqual(match['best_of'], 5)
        first, second = match['players']
        self.assertEqual((first['name'], first['seed'], first['ranking']),
                         ('Jugador 1', 1, 1))
        self.assertTrue(first['photo'].endswith('/1001.png'))
        self.assertEqual(second['ranking'], 2)
        self.assertEqual(atp['tournaments'][0]['surface']['type'], 'dura')

    def test_unknown_tournament_surface_is_none_not_guessed(self):
        data = tenis.collect(dt.date(2026, 12, 15),
                             fetch=self.fake_fetch('Torneo Inventado'))
        self.assertIsNone(data['tours']['wta']['tournaments'][0]['surface'])

    def test_limoges_surface_is_hard_indoor(self):
        data = tenis.collect(dt.date(2026, 12, 16),
                             fetch=self.fake_fetch('Open BLS de Limoges'))
        surface = data['tours']['wta']['tournaments'][0]['surface']
        self.assertEqual(surface['type'], 'dura')
        self.assertTrue(surface['indoor'])

    def test_player_outside_top150_has_no_ranking_or_photo(self):
        ranks = tenis.rankings(rankings_payload())
        p = tenis.player(competitor('9999', 'Fuera del top', 'home'), ranks)
        self.assertIsNone(p['ranking'])
        self.assertIsNone(p['photo'])

    def test_photo_outside_espn_pattern_is_dropped(self):
        payload = rankings_payload()
        payload['rankings'][0]['ranks'][0]['athlete']['headshot'] = \
            'https://example.com/foto.png'
        ranks = tenis.rankings(payload)
        self.assertIsNone(ranks['1001']['photo'])

    def test_verify_rejects_missing_tour(self):
        data = tenis.collect(dt.date(2027, 1, 28), fetch=self.fake_fetch())
        del data['tours']['wta']
        with self.assertRaises(ValueError):
            tenis.verify(data)


if __name__ == '__main__':
    unittest.main()
