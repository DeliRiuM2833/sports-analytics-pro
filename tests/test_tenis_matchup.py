import datetime as dt
import importlib.util
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'update_tenis_matchup', ROOT / 'scripts' / 'update_tenis_matchup.py')
tenis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tenis)

HEADER = ('tourney_id,tourney_name,surface,tourney_date,match_num,'
          'winner_name,loser_name,score,round\n')


def csv_text(rows):
    return HEADER + ''.join(rows)


RECENT = csv_text([
    '2026-1,Torneo Dura,Hard,20260105,1,Ana Uno,Bea Dos,6-4 6-4,F\n',
    '2026-1,Torneo Dura,Hard,20260105,2,Cora Tres,Ana Uno,7-6(3) 6-4,SF\n',
])
ARCHIVE_2025 = csv_text([
    # Mismo cruce que el reciente, con fecha y nombre de torneo
    # distintos: debe fusionarse, no contarse dos veces.
    'x,Torneo Dura Masters,Hard,20251229,1,Ana Uno,Bea Dos,6-4 6-4,F\n',
    '2025-9,Torneo Arcilla,Clay,20250501,1,Bea Dos,Ana Uno,6-3 6-3,SF\n',
    '2025-9,Torneo Arcilla,Clay,20250501,2,Vieja Retirada,Ana Uno,6-1 6-1,QF\n',
    '2025-9,Torneo Arcilla,Clay,20250501,3,Ana Uno,Bea Dos,W/O,QF\n',
])


def fake_fetch(url):
    if url == tenis.MANIFEST_URL:
        files = [{'name': name, 'url': f'https://tml/{name}',
                  'mtime': '2026-01-06', 'size': 1}
                 for tour in ('atp', 'wta')
                 for name in tenis.file_names(tour, 2026)]
        return json.dumps({'files': files})
    if url.startswith('https://tml/'):
        return RECENT
    if url.endswith('_matches_2025.csv'):
        return ARCHIVE_2025
    return HEADER


class MatchupTest(unittest.TestCase):
    def collect(self):
        return tenis.collect(2026, fetch=fake_fetch,
                             start_year=2025, min_pairs=1)

    def test_serie_superficies_y_fusion_de_duplicados(self):
        data = self.collect()
        tenis.verify(data)
        block = data['tours']['atp']
        pair = block['pairs']['ana uno|bea dos']
        self.assertEqual(pair['w'], [1, 1])  # el duplicado no suma
        self.assertEqual(pair['s'], {'dura': [1, 0], 'arcilla': [0, 1]})
        self.assertEqual(pair['last'][0]['t'], 'Torneo Dura Masters')
        # Solo jugadores actuales: la retirada no entra.
        self.assertNotIn('vieja retirada', block['players'])
        self.assertEqual(block['coverage']['meetings'], 3)

    def test_atribucion_cc_y_verify_roto(self):
        data = self.collect()
        self.assertIn('CC BY-NC-SA 4.0', data['attribution'])
        broken = json.loads(json.dumps(data))
        broken['tours']['atp']['pairs']['ana uno|bea dos']['w'] = [9, 9]
        with self.assertRaises(ValueError):
            tenis.verify(broken)

    def test_parse_meeting_excluye_wo(self):
        row = {'tourney_date': '20260105', 'winner_name': 'Ana Uno',
               'loser_name': 'Bea Dos', 'score': 'W/O'}
        self.assertIsNone(tenis.parse_meeting(row))


if __name__ == '__main__':
    unittest.main()
