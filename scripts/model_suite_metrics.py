"""Diagnósticos fuera de muestra: mismos casos y referencias; nunca entrenamiento."""
import statistics

from model_base import finite


def aggregate(observations,player=False):
    games={r['game_id'] for r in observations};dates={r['target_day'] for r in observations}
    minimum=200 if player else 50
    report=dict(status='Validación pendiente',n_observations=len(observations),n_games=len(games),n_dates=len(dates),
        brier=None,mae=None,calibration=None,interval_coverage=None,confidence=None,
        policy=dict(minimum_observations=minimum,minimum_games=50,minimum_dates=10,
                    unit='apariciones agrupadas por partido' if player else 'partidos',
                    note='Umbrales operativos; no certifican calidad ni independencia de los casos.'))
    if len(observations)<minimum or len(games)<50 or len(dates)<10:return report
    markets=set(observations[0]['truth']);magnitudes=set(observations[0]['values'])
    refs=set(observations[0]['refs'])
    if any(set(r['truth'])!=markets or set(r['values'])!=magnitudes or set(r['refs'])!=refs for r in observations):
        raise ValueError('Definiciones o referencias distintas en la evaluación')
    for r in observations:
        for p in [r['prediction'],*r['refs'].values()]:
            if set(p['probabilities'])!=markets or any(not finite(p['probabilities'][k]) or not 0<=p['probabilities'][k]<=1 for k in markets):
                raise ValueError('Probabilidades de evaluación incompatibles')
            if any(not finite(p['means'][k]) or p['means'][k]<0 for k in magnitudes):raise ValueError('Magnitudes de evaluación incompatibles')
        if any(type(v) is not int or v not in (0,1) for v in r['truth'].values()):raise ValueError('Resultado binario inválido')
    names=['model',*sorted(refs)];brier={};mae={};calibration={};coverage={}
    select=lambda r,n:r['prediction'] if n=='model' else r['refs'][n]
    for name in names:
        brier[name]={k:statistics.mean((select(r,name)['probabilities'][k]-r['truth'][k])**2 for r in observations) for k in sorted(markets)}
        mae[name]={k:statistics.mean(abs(select(r,name)['means'][k]-r['values'][k]) for r in observations) for k in sorted(magnitudes)}
    for k in sorted(markets):
        bins=[]
        for lo,hi in [(0,.2),(.2,.4),(.4,.6),(.6,.8),(.8,1.)]:
            chosen=[r for r in observations if lo<=r['prediction']['probabilities'][k] and (r['prediction']['probabilities'][k]<hi or hi==1.)]
            enough=len(chosen)>=10 and len({r['game_id'] for r in chosen})>=10
            bins.append(dict(lower=lo,upper=hi,n=len(chosen),n_games=len({r['game_id'] for r in chosen}),
                mean_predicted=statistics.mean(r['prediction']['probabilities'][k] for r in chosen) if enough else None,
                observed=statistics.mean(r['truth'][k] for r in chosen) if enough else None))
        calibration[k]=bins
    for k in sorted(magnitudes):
        intervals=[r['prediction']['intervals'][k] for r in observations]
        if any(type(i['lower']) is not int or type(i['upper']) is not int or i['lower']<0 or i['lower']>i['upper'] or i['nominal_mass']!=.9 for i in intervals):
            raise ValueError('Intervalos no compatibles')
        coverage[k]=dict(n=len(observations),nominal_mass=.9,
            observed=statistics.mean(int(i['lower']<=r['values'][k]<=i['upper']) for r,i in zip(observations,intervals)),
            mean_width=statistics.mean(i['upper']-i['lower'] for i in intervals),
            note='Cobertura marginal; conteos discretos pueden superar la masa nominal. No es confianza en el pick.')
    report.update(status='Diagnóstico fuera de muestra disponible; requiere revisión',brier=brier,mae=mae,calibration=calibration,interval_coverage=coverage)
    return report
