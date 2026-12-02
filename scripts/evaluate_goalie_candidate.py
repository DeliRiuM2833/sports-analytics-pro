"""Compara modelos de ganador NHL con capturas prepartido archivadas en Git."""

from collections import Counter, defaultdict
from datetime import timedelta
import os
from pathlib import Path
import warnings

from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from audit_model_history import decode_document, git, instant
from build_goals_candidate import goal_dataset, registry_label_publications
from build_model_candidate import checked_source, read_git
from model_base import aggregate_scores, FEATURES, home_only_baseline, MIN_TRAIN, training_before
from model_suite_inputs import goalie_values
from update_lineups import atomic_json
from update_model_suite import day

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'diagnostics/goalie-candidate'
VERSION = 'nhl-winner-goalie-context-5v5-v0.1'
GOALIE_SOURCES = ('goalies', 'goalie_starters')
PREGAME_MARGIN = timedelta(seconds=90)
MODEL_FEATURE_COUNTS = {'xg_only': 1, 'base': 2, 'with_goalies': 3}
MODEL_LABELS = {'xg_only': 'Solo xG', 'base': 'xG + descanso', 'with_goalies': 'xG + descanso + porteros'}


def goalie_snapshot(entry, reader=read_git):
    capture = entry.get('capture') or {}
    refs = capture.get('inputs', {})
    if any(source not in refs for source in GOALIE_SOURCES):
        raise ValueError('Faltan estadísticas archivadas de porteros o titulares')
    captured = instant(capture['captured_at'])
    cutoff = instant(entry['start_time_utc']) - PREGAME_MARGIN
    stats, pairs, stats_time = checked_source(entry, 'goalies', refs['goalies'], reader)
    starters, lineup, starters_time = checked_source(entry, 'goalie_starters', refs['goalie_starters'], reader)
    available = max(captured, stats_time, starters_time)
    if available >= cutoff or max(stats_time, starters_time) > captured:
        raise ValueError('Referencias de porteros fuera del corte prepartido')
    if captured - instant(starters['updated_at']) > timedelta(minutes=90):
        raise ValueError('Titulares archivados con más de 90 minutos de antigüedad')
    if stats.get('calculation_version') != 2 or stats.get('time_unit') != 'seconds':
        raise ValueError('Versión o unidad de estadísticas de porteros sin verificar')

    goalies = {}
    for side in ('home', 'away'):
        starter = lineup[side]
        player_id = str(starter.get('player_id'))
        if starter.get('identity_status') != 'matched' or starter.get('status') not in {'confirmed', 'projected'}:
            raise ValueError(f'Titular sin identidad o condición verificable: {side}')
        summary = goalie_values(pairs[side], entry['game_id']).get(player_id)
        if summary is None:
            raise ValueError(f'Titular sin GSAx/60 a 5v5 verificado: {side}')
        goalies[side] = {**summary, 'status': starter['status']}
    return {
        'goalies': goalies,
        'captured_at': captured.isoformat(),
        'starter_updated_at': starters['updated_at'],
        'input_available_at': available.isoformat(),
        'sources': {name: {key: refs[name][key] for key in ('commit', 'file_sha256')}
                    for name in GOALIE_SOURCES},
    }


def paired_dataset(registry, publications, reader=read_git):
    base = goal_dataset(registry, publications, reader)
    rows, rejected = [], list(base['rejected'])
    for row in base['rows']:
        game_id = row['game_id']
        try:
            snapshot = goalie_snapshot(registry['games'][game_id], reader)
            available = max(instant(row['input_available_at']), instant(snapshot['input_available_at']))
            if available >= instant(row['start_time_utc']) - PREGAME_MARGIN:
                raise ValueError('La combinación de entradas llegó fuera del corte prepartido')
            goalies = snapshot['goalies']
            gap = goalies['home']['gsax60'] - goalies['away']['gsax60']
            rows.append({**row, 'x': [*row['x'], gap],
                         'feature_names': [*FEATURES, 'home_minus_away_gsax_per60_5v5'],
                         'input_available_at': available.isoformat(),
                         'sources': {**row['sources'], **snapshot['sources']},
                         'goalie_snapshot': snapshot})
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            rejected.append(dict(game_id=game_id, stage='goalies', reason=str(error),
                                 result_present=row['y'] is not None))
    return dict(rows=rows, rejected=rejected, base_rows=len(base['rows']))


def fit_variants(training):
    with warnings.catch_warnings():
        warnings.simplefilter('error', ConvergenceWarning)
        return {
            name: make_pipeline(StandardScaler(), LogisticRegression(C=1., solver='lbfgs', max_iter=1000, tol=1e-8))
            .fit([row['x'][:width] for row in training], [row['y'] for row in training])
            for name, width in MODEL_FEATURE_COUNTS.items()
        }


def temporal_evaluation(rows):
    """Repite la prueba por jornada, con el mismo entrenamiento para cada variante."""
    if len({row['game_id'] for row in rows}) != len(rows):
        raise ValueError('Partidos duplicados en el conjunto comparativo')
    eligible = [row for row in rows if row['game_type'] == 2
                and instant(row['input_available_at']) < instant(row['start_time_utc']) - PREGAME_MARGIN]
    by_day = defaultdict(list)
    for row in eligible:
        if row['y'] is not None:
            by_day[row['season'], day(row['start_time_utc'])].append(row)
    observations, folds = [], []
    for (season, target_day), targets in sorted(by_day.items()):
        cutoff = min(instant(row['start_time_utc']) for row in targets) - PREGAME_MARGIN
        training = training_before(eligible, cutoff, target_day, season)
        fold = dict(season=season, date=target_day, training_cutoff=cutoff.isoformat(),
                    training_game_ids=[row['game_id'] for row in training], target_games=len(targets))
        folds.append(fold)
        if len(training) < MIN_TRAIN or {row['y'] for row in training} != {0, 1}:
            fold['status'] = 'Falta muestra de entrenamiento o variedad de resultados'
            continue
        try:
            local = home_only_baseline(training)
            models = fit_variants(training)
        except (ValueError, ConvergenceWarning) as error:
            fold['status'] = f'Ajuste pendiente de revisión: {error}'
            continue
        fold['status'] = 'evaluated'
        for row in sorted(targets, key=lambda item: (item['start_time_utc'], item['game_id'])):
            probabilities = {
                name: float(models[name].predict_proba([row['x'][:width]])[0, 1])
                for name, width in MODEL_FEATURE_COUNTS.items()
            }
            states = {p['status'] for p in row['goalie_snapshot']['goalies'].values()}
            observations.append(dict(game_id=row['game_id'], target_day=target_day, season=season,
                y=row['y'], baseline_equal=.5, baseline_home_only=local, probabilities=probabilities,
                goalie_group='both_confirmed' if states == {'confirmed'} else 'at_least_one_projected'))

    metrics = {
        name: aggregate_scores([{**row, 'p_home': row['probabilities'][name]} for row in observations])
        for name in MODEL_FEATURE_COUNTS
    }
    return dict(kind='retrospective_walk_forward_archived_pregame_inputs',
                observations=observations, folds=folds, metrics=metrics,
                goalie_status_counts=dict(Counter(row['goalie_group'] for row in observations)))


def markdown_summary(data, evaluation):
    counts = evaluation['metrics']['base']
    def fmt(number):
        return '—' if number is None else f'{number:.4f}'

    lines = [
        '# Prueba del aporte de los porteros NHL',
        '',
        'Victoria final con prórroga y shootout. Simulación histórica por jornada con entradas archivadas antes del partido.',
        '',
        f"- Partidos con xG y descanso verificados: **{data['base_rows']}**.",
        f"- Partidos con los dos porteros y su GSAx/60 verificables: **{len(data['rows'])}**.",
        f"- Partidos comparados fuera de muestra: **{counts['n_oos']}** en **{counts['n_dates']}** jornadas.",
        f"- Ambos titulares confirmados: **{evaluation['goalie_status_counts'].get('both_confirmed', 0)}**. "
        f"Al menos un titular proyectado: **{evaluation['goalie_status_counts'].get('at_least_one_projected', 0)}**.",
        '',
        '| Variante | Brier, menor es mejor |',
        '| --- | ---: |',
    ]
    lines.extend(f"| {MODEL_LABELS[name]} | {fmt(metrics['brier_model'])} |"
                 for name, metrics in evaluation['metrics'].items())
    lines.extend([f"| 50/50 | {fmt(counts['brier_equal'])} |", f"| Solo localía | {fmt(counts['brier_home_only'])} |", ''])
    with_goalies = evaluation['metrics']['with_goalies']
    if with_goalies['brier_model'] is None:
        lines.append('Los agregados requieren 50 partidos comparados fuera de muestra y 10 jornadas.')
    else:
        delta = with_goalies['brier_model'] - counts['brier_model']
        lines.append(f'Diferencia al añadir porteros al modelo de xG y descanso: **{delta:+.4f}**.')
        def calibration(cell):
            if cell['mean_predicted'] is None:
                return '—'
            return f"{cell['mean_predicted']:.0%} / {cell['observed_home_win_rate']:.0%}"

        lines.extend(['', '| Intervalo | Base (n) | Base predicho / observado | Con porteros (n) | Porteros predicho / observado |',
                      '| --- | ---: | --- | ---: | --- |'])
        for base, candidate in zip(counts['calibration'], with_goalies['calibration']):
            label = f"{base['lower']:.0%}–{base['upper']:.0%}"
            lines.append(f"| {label} | {base['sample']} | {calibration(base)} | {candidate['sample']} | {calibration(candidate)} |")
    if data['rejected']:
        reasons = Counter(row['reason'] for row in data['rejected'] if row.get('stage') == 'goalies')
        if reasons:
            lines.extend(['', 'Motivos más frecuentes de exclusión de porteros:', ''])
            lines.extend(f'- {count} · {reason}' for reason, count in reasons.most_common(5))
    lines.extend(['', 'La simulación histórica sirve para decidir si vale la pena seguir al candidato en jornadas nuevas.'])
    return '\n'.join(lines) + '\n'


def main():
    registry = decode_document(git('show', 'HEAD:data/nhl/model_registry.json'))
    if registry.get('schema_version') != 1 or registry.get('registry_version') != 1:
        raise ValueError('Formato de registro NHL incompatible con la prueba')
    data = paired_dataset(registry, registry_label_publications(registry))
    evaluation = temporal_evaluation(data['rows'])
    summary = markdown_summary(data, evaluation)
    OUT.mkdir(parents=True, exist_ok=True)
    atomic_json(OUT / 'dataset.json', data)
    atomic_json(OUT / 'report.json', dict(version=VERSION, evaluation=evaluation,
        source_head=git('rev-parse', 'HEAD').decode().strip()))
    (OUT / 'summary.md').write_text(summary, encoding='utf-8')
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with Path(os.environ['GITHUB_STEP_SUMMARY']).open('a', encoding='utf-8') as handle:
            handle.write(summary)
    print(summary, flush=True)


if __name__ == '__main__':
    main()
