"""Regresión de lectura >50 MB y aislamiento de fuentes; ejecutar en Actions."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from audit_model_history import DEFAULT_DOCUMENT_MAX_BYTES, INPUT_DOCUMENT_MAX_BYTES, decode_document, decode_source_document
from update_model_registry import advance, evidence_for_current, instant, status


class InputReadingTests(unittest.TestCase):
    def setUp(self):
        self.gid='2026020310'
        self.game=dict(id=int(self.gid),gameDate='2026-11-13',season=20262027,gameType=2,
            startTimeUTC='2026-11-14T02:00:00Z',gameState='FUT',gameScheduleState='OK',awayTeam={'id':3},homeTeam={'id':23})
        self.schedule=dict(date='2026-11-13',games=[self.game])
        self.document=dict(schema_version=1,date='2026-11-13',updated_at='2026-11-14T01:30:00Z',mode='production',
            games={self.gid:dict(game_id=self.gid,cutoff_date='2026-11-13',cutoff_exclusive=True,status='pregame_snapshot',
                **{side:dict(team_id=tid,form=dict(reference_game_id=int(self.gid),reference_start_time_utc=self.game['startTimeUTC']))
                   for side,tid in [('away',3),('home',23)]})})

    def mock_git(self, players_raw=None, advanced_document=None):
        def fake(*args,**kwargs):
            if args[0]=='show':
                name=args[1].split('/')[-1].removesuffix('.json')
                if name=='players' and players_raw is not None:return players_raw
                doc=advanced_document if name=='advanced' and advanced_document is not None else self.document
                return json.dumps(doc).encode()
            if args[0]=='log':return ('a'*40+'\t2026-11-14T01:31:00Z\n').encode()
            raise AssertionError('Consulta inesperada')
        return fake

    def test_players_over_fifty_mb_keep_content_but_other_sources_keep_original_bound(self):
        document=dict(zero=0,missing=None,text='contenido íntegro')
        raw=json.dumps(document,ensure_ascii=False).encode()+b' '*DEFAULT_DOCUMENT_MAX_BYTES
        original=hashlib.sha256(raw).hexdigest()
        with self.assertRaisesRegex(ValueError,'50 MB'):decode_document(raw)
        self.assertEqual(decode_source_document('players',raw),document)
        with self.assertRaisesRegex(ValueError,'context:.*50 MB'):decode_source_document('context',raw)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),original)

    def test_larger_players_bound_remains_enforced_without_allocating_two_hundred_mb(self):
        with patch.dict(INPUT_DOCUMENT_MAX_BYTES,{'players':10}):
            with self.assertRaisesRegex(ValueError,'players: Documento mayor'):
                decode_source_document('players',b'{"payload":12345}')
        self.assertEqual(INPUT_DOCUMENT_MAX_BYTES['players'],200_000_000)

    def test_malformed_nonfinite_and_non_object_json_are_rejected(self):
        for raw in (b'{',b'{"value":NaN}',b'{"value":Infinity}',b'[]'):
            with self.assertRaisesRegex(ValueError,'players:'):
                decode_source_document('players',raw)
        self.assertIsNone(decode_source_document('players',None))

    def test_unreadable_players_do_not_prevent_other_references_and_are_visible_in_status(self):
        for raw in (b'{"bad":NaN}',b'{'):
            with patch('update_model_registry.git',side_effect=self.mock_git(players_raw=raw)):
                evidence=evidence_for_current(self.schedule)
            refs,rejected=evidence[self.gid]
            self.assertIn('context',refs);self.assertIn('advanced',refs);self.assertNotIn('players',refs)
            self.assertIn('unreadable_published_input: players:',rejected['players'])
            previous=dict(schema_version=1,registry_version=1,games={})
            registry=advance(previous,self.schedule,evidence,instant('2026-11-14T01:32:00Z'))
            state=status(registry,self.schedule,instant('2026-11-14T01:32:00Z'))
            self.assertEqual(state['counts']['input_read_errors'],1)
            self.assertEqual(state['counts']['all_input_refs_and_result'],0)
            self.assertEqual(state['input_read_policy']['source_max_bytes']['players'],200_000_000)
            self.assertIsNone(registry['games'][self.gid]['result'])

    def test_oversized_source_is_flagged_per_game_without_blocking_context(self):
        with patch.dict(INPUT_DOCUMENT_MAX_BYTES,{'players':10}), patch('update_model_registry.git',side_effect=self.mock_git()):
            refs,rejected=evidence_for_current(self.schedule)[self.gid]
        self.assertIn('context',refs);self.assertIn('advanced',refs)
        self.assertNotIn('players',refs)
        self.assertTrue(rejected['players'].startswith('unreadable_published_input: players:'))

    def test_target_leakage_is_still_rejected(self):
        advanced=copy.deepcopy(self.document)
        advanced['games'][self.gid]['away']['periods']={'season':{'expected_game_ids':[self.gid]}}
        with patch('update_model_registry.git',side_effect=self.mock_git(advanced_document=advanced)):
            refs,rejected=evidence_for_current(self.schedule)[self.gid]
        self.assertNotIn('advanced',refs)
        self.assertEqual(rejected['advanced'],'target_in_feature_history')
        self.assertIn('context',refs)

    def test_frozen_capture_is_not_rebuilt_when_source_reading_changes(self):
        with patch('update_model_registry.git',side_effect=self.mock_git()):
            evidence=evidence_for_current(self.schedule)
        previous=dict(schema_version=1,registry_version=1,games={})
        registry=advance(previous,self.schedule,evidence,instant('2026-11-14T01:32:00Z'))
        capture=copy.deepcopy(registry['games'][self.gid]['capture'])
        with patch('update_model_registry.git',side_effect=self.mock_git(players_raw=b'{')):
            later_evidence=evidence_for_current(self.schedule)
        frozen=advance(registry,self.schedule,later_evidence,instant('2026-11-14T03:00:00Z'))
        self.assertTrue(frozen['games'][self.gid]['frozen'])
        self.assertEqual(frozen['games'][self.gid]['capture'],capture)


if __name__=='__main__':
    unittest.main()
