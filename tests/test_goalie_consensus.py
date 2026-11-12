"""Contraste sintético: votos, identidad y corte; sin llamadas de red."""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from goalie_consensus import (build_consensus, espn_observation, nhl_pool,
                              observation, resolve, SOURCE_NAME)
from test_goalie_starters import GAME, SCHEDULE, CHECKED, NOW, props, stats

TEAM = GAME['awayTeam']
REGISTRY = stats()['games'][str(GAME['id'])]['away']['goalies']


def meta(provider='ESPN', checked=CHECKED):
    return {'provider': provider, 'status': 'ok', 'checked_at': checked}


def vote(provider, state='projected', pid='8476883', checked=CHECKED, origin=None):
    row = observation(provider, TEAM, checked, True, None)
    row.update(status=state, player_id=pid, goalie_name='Andrei Vasilevskiy',
               identity_status='matched', can_vote=True, source_url='https://example.com/' + provider.replace(' ', ''),
               origin_url=origin)
    return row


def calculate(rows, checked=CHECKED):
    return resolve(TEAM, rows, GAME['startTimeUTC'], checked)


def scoreboard(state='expected', name='Andrei Vasilevskiy'):
    def competitor(side, code):
        result = {'homeAway': side, 'team': {'abbreviation': code}, 'probables': []}
        if side == 'away':
            result['probables'] = [{'name': 'probableStartingGoalie', 'playerId': 3131,
                'athlete': {'id': '3131', 'position': 'G', 'fullName': name},
                'status': {'type': state}, 'odds': {'value': 'never persisted'}}]
        return result
    return {'events': [{'id': '401000001', 'date': GAME['startTimeUTC'],
             'competitions': [{'competitors': [competitor('away', 'TB'), competitor('home', 'BUF')]}],
             'odds': [{'moneyline': 1.9}]}]}


def landing():
    payload = copy.deepcopy(GAME)
    payload['matchup'] = {'goalieComparison': {'awayTeam': {'leaders': [
        {'playerId': 777, 'firstName': {'default': 'Otro'}, 'lastName': {'default': 'Portero'}},
        {'playerId': 8476883, 'firstName': {'default': 'Andrei'}, 'lastName': {'default': 'Vasilevskiy'}}]},
        'homeTeam': {'leaders': [{'playerId': 99, 'firstName': {'default': 'Portero'}, 'lastName': {'default': 'de prueba'}}]}}}
    return payload


def document(espn=None, page=None, previous=None, now=NOW, espn_meta=None, dfo_meta=None, registry=None):
    return build_consensus(SCHEDULE, stats() if registry is None else registry,
        scoreboard() if espn is None else espn, meta() if espn_meta is None else espn_meta,
        props() if page is None else page, meta('Daily Faceoff') if dfo_meta is None else dfo_meta,
        {str(GAME['id']): (landing(), meta('NHL'))}, previous=previous, now=now)


def away(data):
    return data['games'][str(GAME['id'])]['away']


class GoalieConsensusTests(unittest.TestCase):
    def test_two_projections_are_not_confirmation(self):
        row = calculate([vote('ESPN'), vote('Daily Faceoff')])
        self.assertEqual((row['status'], row['verification'], row['support_count']), ('projected', 'consensus_projected', 2))
        self.assertEqual(row['confirmation_count'], 0)
        self.assertFalse(row['independence_verified'])

    def test_one_explicit_confirmation_with_matching_projection_has_backing(self):
        row = calculate([vote('ESPN', 'confirmed'), vote('Daily Faceoff')])
        self.assertEqual((row['status'], row['verification'], row['support_count'], row['confirmation_count']), ('confirmed', 'consensus', 2, 1))
        self.assertEqual(row['source_name'], 'ESPN')
        self.assertEqual(row['primary_checked_at'], CHECKED)

    def test_one_confirmation_keeps_single_source_label(self):
        row = calculate([vote('ESPN', 'confirmed')])
        self.assertEqual((row['verification'], row['support_count']), ('single_source', 1))

    def test_conflicting_confirmations_are_disputed(self):
        row = calculate([vote('ESPN', 'confirmed'), vote('Daily Faceoff', 'confirmed', '99')])
        self.assertEqual(row['verification'], 'disputed')
        self.assertEqual(row['status'], 'pending')
        self.assertIsNone(row['player_id'])

    def test_conflicting_projections_are_disputed(self):
        self.assertEqual(calculate([vote('ESPN'), vote('Daily Faceoff', pid='99')])['verification'], 'disputed')

    def test_confirmation_beats_projection_but_disagreement_is_recorded(self):
        row = calculate([vote('ESPN', 'confirmed'), vote('Daily Faceoff', pid='99')])
        self.assertEqual(row['player_id'], '8476883')
        self.assertTrue(row['projection_disagreement'])
        self.assertEqual(row['verification'], 'single_source')

    def test_same_report_is_counted_once_despite_two_websites(self):
        row = calculate([vote('ESPN', 'confirmed', origin='https://twitter.com/autor/status/123?x=1'),
                         vote('Daily Faceoff', 'confirmed', origin='https://x.com/autor/status/123')])
        self.assertEqual((row['support_count'], row['confirmation_count'], row['evidence_group_count']), (2, 1, 1))
        self.assertEqual(row['verification'], 'single_source')

    def test_stale_future_and_poststart_observations_do_not_vote(self):
        for checked in ('2026-11-11T22:00:00Z', '2026-11-11T23:31:00Z', GAME['startTimeUTC']):
            with self.subTest(checked=checked):
                row = calculate([vote('ESPN', 'confirmed', checked=checked)])
                self.assertEqual(row['support_count'], 0)
                self.assertEqual(row['status'], 'pending')

    def test_publication_must_precede_query_and_start(self):
        source = vote('ESPN', 'confirmed'); source['reported_at'] = GAME['startTimeUTC']
        self.assertEqual(calculate([source])['status'], 'pending')

    def test_provider_is_one_vote_and_latest_uses_instant_not_string_order(self):
        old = vote('ESPN', 'confirmed', checked='2026-11-11T23:25:00+00:00')
        new = vote('ESPN', 'projected', checked='2026-11-11T19:29:00-04:00')
        row = calculate([old, new])
        self.assertEqual(row['support_count'], 1)
        self.assertEqual(row['status'], 'projected')

    def test_espn_provider_id_is_not_nhl_id(self):
        row = espn_observation(scoreboard('confirmed'), meta(), GAME, 'away', REGISTRY)
        self.assertEqual(row['player_id'], '8476883')
        self.assertEqual(row['source_player_id'], '3131')
        self.assertEqual(row['status'], 'confirmed')
        self.assertIsNone(row['reported_at'])
        self.assertIsNone(row['origin_url'])

    def test_espn_exact_fixture_and_canonical_identity_required(self):
        for mutate in (
            lambda p: p['events'][0].update(date='2026-11-12T01:00:00Z'),
            lambda p: p['events'][0]['competitions'][0]['competitors'][0]['team'].update(abbreviation='PHI'),
            lambda p: p['events'][0]['competitions'][0]['competitors'][0]['probables'][0]['athlete'].update(fullName='Otro nombre'),
            lambda p: p['events'][0]['competitions'][0]['competitors'][0]['probables'][0].update(playerId=99),
        ):
            payload = scoreboard(); mutate(payload)
            self.assertFalse(espn_observation(payload, meta(), GAME, 'away', REGISTRY)['can_vote'])

    def test_espn_ambiguous_fixture_and_unknown_status_abstain(self):
        payload = scoreboard(); payload['events'].append(copy.deepcopy(payload['events'][0]))
        self.assertFalse(espn_observation(payload, meta(), GAME, 'away', REGISTRY)['can_vote'])
        self.assertFalse(espn_observation(scoreboard('undocumented'), meta(), GAME, 'away', REGISTRY)['can_vote'])

    def test_nhl_comparison_is_identity_registry_never_a_starter_vote(self):
        self.assertEqual(set(nhl_pool(landing(), GAME, 'away')), {'777', '8476883'})
        data = document(espn=scoreboard('confirmed'))
        nhl = next(r for r in away(data)['sources'] if r['provider'] == 'NHL')
        self.assertTrue(nhl['available'])
        self.assertFalse(nhl['counted'])
        self.assertIsNone(nhl['player_id'])
        self.assertEqual(away(data)['player_id'], '8476883')

    def test_wrong_nhl_fixture_cannot_supply_identity(self):
        payload = landing(); payload['homeTeam']['id'] = 999
        self.assertEqual(nhl_pool(payload, GAME, 'away'), {})
        payload = landing(); payload['startTimeUTC'] = None
        self.assertEqual(nhl_pool(payload, GAME, 'away'), {})

    def test_nhl_identities_can_match_when_daily_stats_are_unavailable(self):
        data = document(registry={})
        self.assertEqual(away(data)['player_id'], '8476883')
        self.assertEqual(away(data)['verification'], 'consensus_projected')

    def test_dfo_pending_named_candidate_does_not_vote(self):
        page = props(); page['data'][0]['awayNewsStrengthName'] = None
        data = document(page=page)
        self.assertEqual(away(data)['support_count'], 1)
        self.assertEqual(away(data)['verification'], 'projected_single')

    def test_one_provider_failure_does_not_erase_other_valid_confirmation(self):
        data = document(espn=scoreboard('confirmed'), dfo_meta={'status': 'error'})
        self.assertEqual(away(data)['status'], 'confirmed')
        self.assertEqual(away(data)['support_count'], 1)
        self.assertFalse(next(r for r in away(data)['sources'] if r['provider'] == 'Daily Faceoff')['available'])

    def test_synthetic_build_only_persists_whitelisted_fields(self):
        data = document(espn=scoreboard('confirmed'))
        self.assertEqual(data['source']['name'], SOURCE_NAME)
        self.assertNotIn('moneyline', json.dumps(data).lower())
        self.assertNotIn('fantasysalary', json.dumps(data).lower())
        self.assertNotIn('odds', json.dumps(data).lower())
        self.assertEqual(away(data)['verification'], 'consensus')

    def test_snapshot_freezes_prestart_without_retrospective_confirmation(self):
        old = document()
        after = datetime(2026, 11, 12, 1, tzinfo=timezone.utc)
        new = document(espn=scoreboard('confirmed'), previous=old, now=after)
        self.assertTrue(new['games'][str(GAME['id'])]['frozen'])
        self.assertEqual(away(new)['status'], 'projected')
        self.assertEqual(new['source']['checked_at'], CHECKED)
        absent = document(now=after)
        self.assertEqual(absent['games'][str(GAME['id'])]['status'], 'no_pregame_snapshot')
        self.assertIsNone(away(absent)['player_id'])


if __name__ == '__main__':
    unittest.main()
