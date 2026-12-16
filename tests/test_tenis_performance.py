import csv
import datetime as dt
import importlib.util
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'update_tenis_performance',
    ROOT / 'scripts' / 'update_tenis_performance.py')
tenis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tenis)

HEADER = [
    'tourney_id', 'tourney_name', 'surface', 'indoor', 'tourney_date',
    'match_num', 'winner_name', 'winner_hand', 'winner_rank',
    'loser_name', 'loser_hand', 'loser_rank', 'score', 'best_of',
    'round', 'minutes',
    'w_ace', 'w_df', 'w_svpt', 'w_1stIn', 'w_1stWon', 'w_2ndWon',
    'w_SvGms', 'w_bpSaved', 'w_bpFaced',
    'l_ace', 'l_df', 'l_svpt', 'l_1stIn', 'l_1stWon', 'l_2ndWon',
    'l_SvGms', 'l_bpSaved', 'l_bpFaced',
]


def row(**overrides):
    base = {key: '' for key in HEADER}
    base.update({
        'tourney_id': '2026-1', 'tourney_name': 'Torneo Dura',
        'surface': 'Hard', 'indoor': 'O', 'tourney_date': '20260105',
        'match_num': '1', 'winner_name': 'Ana Uno', 'winner_hand': 'R',
        'winner_rank': '5', 'loser_name': 'Bea Dos', 'loser_hand': 'L',
        'loser_rank': '8', 'score': '6-4 7-6(3)', 'best_of': '3',
        'round': 'F', 'minutes': '90',
        'w_ace': '5', 'w_df': '1', 'w_svpt': '60', 'w_1stIn': '36',
        'w_1stWon': '27', 'w_2ndWon': '12', 'w_SvGms': '10',
        'w_bpSaved': '2', 'w_bpFaced': '3',
        'l_ace': '2', 'l_df': '4', 'l_svpt': '55', 'l_1stIn': '33',
        'l_1stWon': '20', 'l_2ndWon': '8', 'l_SvGms': '11',
        'l_bpSaved': '1', 'l_bpFaced': '4',
    })
    base.update(overrides)
    return base


def toy_rows():
    return [
        row(),  # Ana vence a Bea en dura, con tiebreak
        row(tourney_id='2026-2', tourney_name='Torneo Arcilla',
            surface='Clay', tourney_date='20260501',
            winner_name='Bea Dos', winner_hand='L', winner_rank='9',
            loser_name='Ana Uno', loser_hand='R', loser_rank='6',
            score='4-6 6-3 7-6(5)', minutes='150'),
        row(tourney_id='2025-3', tourney_name='Torneo Grama',
            surface='Grass', tourney_date='20250701',
            loser_name='Cid Tres', loser_hand='R', loser_rank='50',
            score='6-4 6-4'),
        # Fila con quiebres imposibles: bpFaced-bpSaved (7) > SvGms (5).
        row(tourney_id='2026-4', tourney_date='20260201',
            winner_name='Cid Tres', winner_rank='40',
            score='6-4 6-4', w_SvGms='5', w_bpSaved='0', w_bpFaced='7'),
        # RET sin estadísticas: cuenta en forma/récord, no en saque.
        row(tourney_id='2026-5', tourney_date='20260301',
            winner_name='Cid Tres', winner_rank='40',
            loser_name='Dee Cuatro', loser_hand='R', loser_rank='80',
            score='6-4 3-2 RET', minutes='55',
            **{k: '' for k in HEADER if k.startswith(('w_', 'l_'))}),
        # W/O: excluido de todo.
        row(tourney_id='2026-6', tourney_date='20260401', score='W/O'),
    ]


def csv_text(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=HEADER)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


class TenisPerformanceTest(unittest.TestCase):
    def setUp(self):
        self.matches, self.removed = tenis.dedupe(
            [m for m in map(tenis.parse_match, toy_rows()) if m])
        self.players = tenis.aggregate(
            self.matches, 2026, dt.date(2026, 5, 10))
        self.ana = self.players['ana uno']
        self.bea = self.players['bea dos']
        self.cid = self.players['cid tres']

    def test_wo_excluded_and_ret_counts_without_serve(self):
        self.assertEqual(len(self.matches), 5)
        self.assertEqual(self.cid['rec']['season'], [2, 0])
        # Solo el partido válido de 2026 aporta muestra de saque.
        self.assertEqual(self.cid['srv']['season']['m'], 1)
        self.assertEqual(self.players['dee cuatro']['form'][0]['sc'],
                         '4-6 2-3 RET')

    def test_serve_and_return_aggregates(self):
        # Temporada de Ana: partido 1 (stats de ganadora) + partido 2
        # (stats de perdedora, mismas cifras de juguete).
        serve = self.ana['srv']['dura']
        self.assertEqual(serve['m'], 1)
        self.assertEqual(serve['fp'], 0.6)
        self.assertEqual(serve['fw'], 0.75)
        self.assertEqual(serve['sw'], 0.5)
        self.assertEqual(serve['sp'], 0.65)
        self.assertEqual(serve['hold'], 0.9)
        self.assertEqual(serve['ace'], 5.0)
        self.assertEqual(serve['df'], 1.0)
        self.assertEqual(serve['bps'], 0.667)
        returning = self.ana['ret']['dura']
        self.assertEqual(returning['rp'], 0.491)
        self.assertEqual(returning['r1'], 0.394)
        self.assertEqual(returning['r2'], 0.636)
        self.assertEqual(returning['brk'], 0.273)
        self.assertEqual(returning['bpc'], 0.75)

    def test_invalid_hold_row_discarded_only_for_hold_break(self):
        # Cid en 2026: único partido con saque es el de quiebres
        # imposibles; hold queda sin datos pero bp salvados sí cuenta.
        self.assertIsNone(self.cid['srv']['season']['hold'])
        self.assertEqual(self.cid['srv']['season']['bps'], 0.0)
        # Y el break de Bea no incluye ese partido: solo los dos suyos.
        self.assertEqual(self.bea['ret']['season']['m'], 3)

    def test_form_loser_perspective_and_records(self):
        self.assertEqual(self.ana['rec']['season'], [1, 1])
        self.assertEqual(self.ana['rec']['dura'], [1, 0])
        self.assertEqual(self.ana['rec']['arcilla'], [0, 1])
        self.assertEqual(len(self.ana['form']), 3)  # incluye 2025
        bea_vs_ana = [m for m in self.bea['form']
                      if m['o'] == 'Ana Uno' and m['s'] == 'dura'][0]
        self.assertEqual(bea_vs_ana['sc'], '4-6 6-7(3)')
        self.assertEqual(bea_vs_ana['w'], 0)

    def test_vs_types_tiebreak_decider_and_first_set(self):
        vs = self.ana['vs']
        self.assertEqual(vs['top10'], [1, 1])
        self.assertEqual(vs['zurdos'], [1, 1])
        self.assertEqual(vs['tb'], [1, 1])
        self.assertEqual(vs['decisivo'], [0, 1])
        self.assertEqual(vs['cierra'], [1, 1])
        self.assertEqual(vs['remonta'], [0, 0])
        self.assertEqual(self.bea['vs']['remonta'], [1, 2])

    def test_load_approximate_by_tournament_start(self):
        self.assertEqual(self.ana['load'],
                         {'dias': 9, 'm14': 1, 'min14': 150})
        self.assertEqual(self.ana['last'], '2026-05-01')
        self.assertEqual(self.ana['rank'], 6)
        self.assertEqual(self.ana['hand'], 'R')

    def test_dedupe_keeps_most_complete_row(self):
        incomplete = row(**{k: '' for k in HEADER
                            if k.startswith(('w_', 'l_'))})
        matches, removed = tenis.dedupe(
            [tenis.parse_match(incomplete), tenis.parse_match(row())])
        self.assertEqual(removed, 1)
        self.assertIsNotNone(matches[0]['winner']['serve'])

    def test_collect_and_verify_with_fake_source(self):
        rows = toy_rows()
        files = {
            '2025.csv': csv_text([rows[2]]),
            '2026.csv': csv_text(rows[:2] + rows[3:]),
            'ongoing_tourneys.csv': csv_text([row()]),  # duplicado
            '2025_wta.csv': csv_text([]),
            '2026_wta.csv': csv_text([row(
                winner_name='Eve Cinco', loser_name='Fay Seis')]),
            'wta_ongoing_tourneys.csv': csv_text([]),
        }
        manifest = [{'name': name, 'url': f'https://example.test/{name}',
                     'size': len(text), 'mtime': '2026-05-02T00:00:00Z'}
                    for name, text in files.items()]

        def fetch(url):
            if url == tenis.MANIFEST_URL:
                return json.dumps({'count': len(manifest),
                                   'files': manifest})
            return files[url.rsplit('/', 1)[-1]]

        data = tenis.collect(2026, dt.date(2026, 5, 10),
                             fetch=fetch, min_matches=0)
        report = tenis.verify(data)
        self.assertEqual([r[0] for r in report], ['atp', 'wta'])
        atp = data['tours']['atp']
        self.assertEqual(atp['coverage']['duplicates_removed'], 1)
        self.assertEqual(atp['coverage']['wo_excluded'], 1)
        self.assertEqual(atp['source_through'], '2026-05-01')
        self.assertEqual(data['tours']['wta']['coverage']['players'], 2)

        broken = json.loads(json.dumps(data))
        broken['tours']['atp']['players']['ana uno']['srv']['season']['fp'] = 1.5
        with self.assertRaises(ValueError):
            tenis.verify(broken)

    def test_normalize_name(self):
        self.assertEqual(tenis.normalize_name('Félix Auger-Aliassime'),
                         'felix auger aliassime')
        self.assertEqual(tenis.normalize_name('Iga Świątek'), 'iga swiatek')


if __name__ == '__main__':
    unittest.main()
