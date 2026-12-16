import datetime as dt
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'update_tenis_elo', ROOT / 'scripts' / 'update_tenis_elo.py')
elo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(elo)

HEADER = ('tourney_id,tourney_name,surface,tourney_date,match_num,'
          'winner_name,loser_name,score,round\n')


def rows(winner, loser, count, surface='Hard', start=1):
    # Marcador y fecha distintos por fila: si no, la fusión de
    # duplicados entre fuentes los colapsa en un solo partido.
    return ''.join(
        f'2026-{start + i},Torneo,{surface},2026{1 + i // 28:02d}'
        f'{1 + i % 28:02d},{start + i},{winner},{loser},'
        f'6-{i % 5} 6-{(i // 5) % 5},R32\n' for i in range(count))


RECENT = HEADER + rows('Ana Uno', 'Bea Dos', 25) \
    + rows('Cora Tres', 'Ana Uno', 3, start=100)
ARCHIVE = HEADER + rows('Bea Dos', 'Ana Uno', 5, surface='Clay')


def fake_fetch(url):
    if url == elo.MANIFEST_URL:
        files = [{'name': name, 'url': f'https://tml/{name}'}
                 for tour in ('atp', 'wta')
                 for name in elo.file_names(tour, 2026)]
        return json.dumps({'files': files})
    if url.startswith('https://tml/'):
        return RECENT
    if url.endswith('_matches_2025.csv'):
        return ARCHIVE
    return HEADER


NOW = dt.datetime(2026, 1, 10, 12, 0, tzinfo=dt.timezone.utc)


def context(matches, updated=NOW):
    return {
        'schema_version': 1, 'source': 'ESPN',
        'updated_at': updated.isoformat(),
        'tours': {
            tour: {
                'tournaments': [{
                    'id': 't1', 'name': 'Torneo Dura',
                    'surface': {'type': 'dura', 'indoor': False,
                                'source': 'tabla propia'},
                }],
                'matches': matches if tour == 'wta' else [],
            } for tour in ('atp', 'wta')
        },
    }


def match(mid='1', start='2026-01-11T15:00:00+00:00', state='pre',
          complete=False, winner=None, names=('Ana Uno', 'Bea Dos')):
    return {
        'id': mid, 'tournament_id': 't1', 'start': start,
        'state': state, 'complete': complete, 'retired': False,
        'players': [
            {'id': 'a1', 'name': names[0], 'ranking': 10,
             'winner': winner == 0},
            {'id': 'b2', 'name': names[1], 'ranking': 40,
             'winner': winner == 1},
        ],
    }


class EloTest(unittest.TestCase):
    def ratings(self):
        return elo.collect_ratings(2026, fetch=fake_fetch,
                                   start_year=2025, min_players=1)

    def test_ratings_general_y_superficie(self):
        ratings = self.ratings()
        ana = ratings['wta']['players']['ana uno']
        bea = ratings['wta']['players']['bea dos']
        self.assertGreater(ana['elo'], bea['elo'])
        self.assertEqual(ana['matches'], 25 + 3 + 5)
        self.assertIn('dura', ana['surfaces'])
        self.assertIn('arcilla', ana['surfaces'])
        # Cora solo aparece en lo reciente: sigue siendo actual.
        self.assertIn('cora tres', ratings['wta']['players'])

    def test_captura_prepartido_y_referencias(self):
        ratings = self.ratings()
        doc = elo.build(context([match()]), ratings, None, NOW)
        elo.verify(doc, NOW)
        self.assertEqual(doc['coverage']['new'], 1)
        forecast = next(iter(doc['forecasts'].values()))
        self.assertGreater(forecast['p'][0], 0.5)
        self.assertEqual(forecast['reference']['coin'], [0.5, 0.5])
        self.assertGreater(forecast['reference']['ranking'][0], 0.5)
        self.assertEqual(forecast['surface'], 'dura')

    def test_sin_cruce_o_sin_muestra_no_captura(self):
        ratings = self.ratings()
        doc = elo.build(context([
            match('1', names=('Ana Uno', 'Desconocida Total')),
            match('2', names=('Ana Uno', 'Cora Tres')),
        ]), ratings, None, NOW)
        self.assertEqual(doc['coverage']['new'], 0)
        self.assertEqual(doc['coverage']['skipped'],
                         {'sin_cruce': 1, 'elo_insuficiente': 1})

    def test_no_captura_tarde_ni_lejos(self):
        ratings = self.ratings()
        doc = elo.build(context([
            match('1', start='2026-01-10T12:10:00+00:00'),
            match('2', start='2026-01-20T15:00:00+00:00'),
        ]), ratings, None, NOW)
        self.assertEqual(doc['coverage']['eligible'], 0)
        self.assertEqual(doc['coverage']['new'], 0)

    def test_registro_inmutable_y_evaluacion(self):
        ratings = self.ratings()
        first = elo.build(context([match()]), ratings, None, NOW)
        later = NOW + dt.timedelta(days=2)
        played = match(state='post', complete=True, winner=0)
        second = elo.build(context([played], updated=later),
                           ratings, first, later)
        elo.verify(second, later)
        key = next(iter(first['forecasts']))
        self.assertEqual(second['forecasts'][key], first['forecasts'][key])
        self.assertEqual(second['results'][key]['winner'], 0)
        overall = second['evaluation']['overall']
        self.assertEqual(overall['n'], 1)
        self.assertLess(overall['model_brier'], overall['coin_brier'])
        self.assertEqual(overall['ranking']['n'], 1)
        self.assertFalse(overall['first_review'])

    def test_contexto_viejo_no_captura(self):
        ratings = self.ratings()
        stale = NOW - dt.timedelta(hours=40)
        with self.assertRaises(ValueError):
            elo.build(context([match()], updated=stale),
                      ratings, None, NOW)

    def test_referencia_ranking_sin_ranking(self):
        self.assertIsNone(elo.ranking_reference(None, 40))
        self.assertIsNone(elo.ranking_reference(10, None))
        p = elo.ranking_reference(1, 100)
        self.assertGreater(p[0], 0.9)
        self.assertAlmostEqual(sum(p), 1.0)


if __name__ == '__main__':
    unittest.main()
