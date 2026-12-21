"""Publicar rendimiento individual en Actions, respetando cada captura prepartido."""
import argparse
import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import build_players_candidate as builder
from lineup_data import instant
from player_sources import NhlSourceUnavailable
from update_lineups import atomic_json

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / 'data/nhl/players.json'
BLOCKED = {'LIVE', 'CRIT', 'FINAL', 'OFF'}
POLICY = 'per_player_team_reference_v1'


def valid_pair(pair, game):
    try:
        if not pair or pair.get('status') not in {'pregame_candidate', 'pregame_snapshot'}:
            return False
        if (pair['game_id'] != str(game['id']) or pair['start_time_utc'] != game['startTimeUTC'] or
                instant(pair['observed_at']) >= instant(game['startTimeUTC']) or pair.get('cutoff_exclusive') is not True):
            return False
        cutoff = instant(game['startTimeUTC']).astimezone(ZoneInfo('America/New_York')).date().isoformat()
        if pair.get('cutoff_date') != cutoff:
            return False
        for side in ('away', 'home'):
            team = pair[side]
            if team['team_id'] != game[side + 'Team']['id'] or not team['players']:
                return False
            for pid, player in team['players'].items():
                if player['player_id'] != pid:
                    return False
                for window in ('season', 'last10', 'last5'):
                    period = player['periods'][window]
                    n = period['sample_appearances']
                    if not isinstance(n, int) or n < 0 or (window != 'season' and n > int(window[4:])):
                        return False
                    ref = period['situations']['general']['expected_game_ids']
                    for situation in ('general', '5v5', '5v4', '4v5'):
                        data = period['situations'][situation]
                        ids = data['expected_game_ids']
                        if (data['situation'] != situation or data['sample_appearances'] != n or len(set(ids)) != n or
                                ids != ref or data['game_ids'] != ids or str(game['id']) in ids):
                            return False
                if any(r['game_id'] == str(game['id']) or r['date'] >= cutoff for r in player.get('recent_games', [])):
                    return False
        return True
    except (KeyError, ValueError, TypeError):
        return False


def trusted_document(data, schedule):
    return bool(data and data.get('date') == schedule['date'] and data.get('schema_version') == 1 and
                data.get('calculation_version') == 2 and data.get('official_coverage_policy') == POLICY)


def needs_retry(schedule, previous, now):
    """Reintenta huecos de cobertura, no una discrepancia documentada invariable cada hora."""
    trusted = previous if trusted_document(previous, schedule) else {}
    for game in schedule['games']:
        if game.get('gameState') in BLOCKED or now >= instant(game['startTimeUTC']):
            continue
        pair = trusted.get('games', {}).get(str(game['id']))
        if not valid_pair(pair, game) or pair.get('refresh_error'):
            return True
        if (now - instant(pair['observed_at'])).total_seconds() > 26 * 3600:
            return True
        audit = pair.get('source_audit', trusted.get('sources', {}))
        if not audit or any(s.get('moneypuck_lines', {}).get('invalid_records', 0) > 0 or
                            s.get('moneypuck_skaters', {}).get('invalid_records', 0) > 0 for s in audit.values()):
            return True
        for side in ('away', 'home'):
            for player in pair[side]['players'].values():
                for period in player['periods'].values():
                    if period['sample_appearances'] and not period.get('usage_coverage_verified'):
                        return True
                    for data in period['situations'].values():
                        if not data['sample_appearances'] or data['coverage_verified']:
                            continue
                        reasons = [issue.get('reason', '') for issue in data.get('issues', [])]
                        if not reasons or any(not (r.startswith('source_difference_') or r == 'official_fields_quarantined') for r in reasons):
                            return True
    return False


def promote(schedule, candidate, previous, now):
    if not trusted_document(candidate, schedule) or instant(candidate['updated_at']) > now:
        raise ValueError('Candidato de rendimiento incompatible o futuro')
    result = copy.deepcopy(candidate)
    result.update(mode='production', updated_at=now.isoformat(), refresh_policy='daily_with_incomplete_coverage_retries')
    old_doc = previous if trusted_document(previous, schedule) and previous.get('mode') == 'production' else {}
    for game in schedule['games']:
        gid = str(game['id'])
        pair, old = result['games'].get(gid), old_doc.get('games', {}).get(gid)
        start = instant(game['startTimeUTC'])
        if now >= start or game.get('gameState') in BLOCKED:
            # Si el calendario ya indica LIVE antes de su hora prevista, solo se admite una captura ya publicada.
            safe = old if valid_pair(old, game) else pair if now >= start and valid_pair(pair, game) else None
            if safe:
                result['games'][gid] = copy.deepcopy(safe)
                result['games'][gid].update(status='pregame_snapshot', frozen=True)
                result['games'][gid].setdefault('source_audit', copy.deepcopy(candidate['sources']))
            else:
                result['games'][gid] = dict(game_id=gid, start_time_utc=game['startTimeUTC'], status='no_pregame_snapshot', observed_at=None, frozen=True)
        elif valid_pair(pair, game) and instant(pair['observed_at']) <= now:
            pair.update(status='pregame_snapshot', frozen=False, source_audit=copy.deepcopy(candidate['sources']))
        elif valid_pair(old, game):
            result['games'][gid] = copy.deepcopy(old)
            result['games'][gid]['refresh_error'] = 'Se conserva la captura anterior; la actualización no produjo un candidato válido.'
        else:
            result['games'][gid] = dict(game_id=gid, start_time_utc=game['startTimeUTC'], status='no_pregame_snapshot', observed_at=None, frozen=False)
    result['structural_coverage_complete'] = all(valid_pair(result['games'].get(str(g['id'])), g) for g in schedule['games'])
    players = [p for pair in result['games'].values() for side in ('away', 'home') for p in pair.get(side, {}).get('players', {}).values()]
    result['counts'] = dict(players=len(players), players_with_sample=sum(p['periods']['season']['sample_appearances'] > 0 for p in players),
                            players_without_sample=sum(p['periods']['season']['sample_appearances'] == 0 for p in players))
    result['coverage_verified'] = result['structural_coverage_complete'] and not result.get('source_issues') and all(
        not period['sample_appearances'] or (period.get('usage_coverage_verified') and all(d['coverage_verified'] for d in period['situations'].values()))
        for p in players for period in p['periods'].values())
    return result


def main(directory=None, builder_main=None):
    if directory is None and os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Ejecutar la actualización de rendimiento desde GitHub Actions.')
    only_incomplete = False
    if directory is None:
        parser = argparse.ArgumentParser()
        parser.add_argument('--only-incomplete', action='store_true')
        only_incomplete = parser.parse_args().only_incomplete
    directory = Path(directory) if directory is not None else ROOT / 'data/nhl'
    destination = directory / 'players.json'
    schedule = json.loads((directory / 'schedule.json').read_text())
    if schedule['date'] != datetime.now(ZoneInfo('America/Caracas')).date().isoformat():
        raise ValueError('Actualizar primero el calendario de Caracas')
    previous = json.loads(destination.read_text()) if destination.exists() else None
    attempted = datetime.now(timezone.utc)
    if only_incomplete and not needs_retry(schedule, previous, attempted):
        print('Sin huecos recuperables antes del inicio. Se conservan las diferencias entre fuentes y las capturas congeladas.')
        return
    try:
        (builder_main or builder.main)()
    except NhlSourceUnavailable as error:
        if not destination.exists():
            raise
        print(
            '::warning::Rendimiento individual NHL sin actualizar: '
            f'{error}. Se conserva players.json anterior '
            'con su fecha de captura; se reintenta en el próximo ciclo.',
            flush=True,
        )
        return
    candidate = json.loads((ROOT / 'diagnostics/players-b5/players-candidate.json').read_text())
    if instant(candidate['updated_at']) < attempted:
        raise ValueError('Candidato anterior al intento actual; se conserva producción')
    result = promote(schedule, candidate, previous, datetime.now(timezone.utc))
    atomic_json(destination, result)
    print('Rendimiento publicado. Cobertura estructural:', result['structural_coverage_complete'])
    for pair in result['games'].values():
        print(pair['game_id'], pair['status'], 'congelada=', pair['frozen'])


if __name__ == '__main__':
    main()
