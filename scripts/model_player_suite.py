"""Modelos marginales de conteos oficiales, condicionales a participación real."""
import math
import statistics
import warnings
from importlib.metadata import version as package_version

from scipy.stats import poisson
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import PoissonRegressor

from model_base import finite
from model_goals import fingerprint

VERSION='nhl-player-counts-usage-v0.1'
TARGETS={'shots':(1.5,2.5,3.5),'goals':(.5,),'assists':(.5,),'points':(.5,1.5)}
MIN_GAMES=20
MIN_APPEARANCES=80
FEATURES=('official_rate_per60','opponent_sog_against60_5v5')


def fit(rows,target):
    rows=[r for r in rows if target in r.get('rates',{}) and r.get('actual',{}).get(target) is not None]
    if target in {'goals','assists','points'}:
        # Misma muestra G/A/P: E[puntos] = E[goles] + E[asistencias].
        rows=[r for r in rows if all(k in r['rates'] and r['actual'].get(k) is not None for k in ('goals','assists','points'))]
    games={r['game_id'] for r in rows}
    if target not in TARGETS or len(rows)<MIN_APPEARANCES or len(games)<MIN_GAMES:
        raise ValueError('Se requieren 80 apariciones y 20 partidos distintos para '+target)
    if len({(r['game_id'],r['player_id']) for r in rows})!=len(rows):raise ValueError('Apariciones duplicadas')
    if any(type(r['actual'][target]) is not int or r['actual'][target]<0 for r in rows):raise ValueError('Conteos oficiales inválidos')
    if target in {'goals','assists','points'} and any(r['actual']['points']!=r['actual']['goals']+r['actual']['assists'] for r in rows):
        raise ValueError('Puntos no coinciden con goles y asistencias')
    if target=='points':
        goals=fit(rows,'goals');assists=fit(rows,'assists')
        return dict(version=VERSION,target=target,features=['components: goals and assists'],components=dict(goals=goals,assists=assists),
            training_games=len(games),training_appearances=len(rows),training_game_ids=sorted(games),
            training_sha256=fingerprint(dict(goals=goals['training_sha256'],assists=assists['training_sha256'])),
            configuration=dict(distribution='sum_of_two_conditionally_independent_poisson_counts',
                definition='points mean and rate = goals + assists; dependence assumption requires out-of-sample validation'))
    x=[[r['rates'][target],r['opponent_sog_against60_5v5']] for r in rows]
    exposure=[r['expected_minutes']/60 for r in rows]
    if any(not all(finite(v) and v>=0 for v in a) for a in x) or any(not finite(e) or e<=0 for e in exposure):
        raise ValueError('Tasas o minutos ausentes')
    if sum(r['actual'][target] for r in rows)==0:raise ValueError('No hay conteos positivos para ajustar '+target)
    means=[statistics.mean(a[j] for a in x) for j in range(2)]
    scales=[statistics.pstdev(a[j] for a in x) or 1. for j in range(2)]
    design=[[(a[j]-means[j])/scales[j] for j in range(2)] for a in x]
    estimator=PoissonRegressor(alpha=1.,max_iter=2000,tol=1e-8)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always',ConvergenceWarning)
        estimator.fit(design,[r['actual'][target]/e for r,e in zip(rows,exposure)],sample_weight=exposure)
        if any(issubclass(w.category,ConvergenceWarning) for w in caught):raise ValueError('El modelo de jugadores no convergió')
    coefficients=[float(b) for b in estimator.coef_];intercept=float(estimator.intercept_)
    if not all(finite(v) for v in coefficients+[intercept]):raise ValueError('Coeficientes no finitos')
    provenance=[{k:r.get(k) for k in ('game_id','player_id','rates','expected_minutes','opponent_sog_against60_5v5','actual','sources','input_available_at','label_available_at')} for r in sorted(rows,key=lambda r:(r['game_id'],r['player_id']))]
    return dict(version=VERSION,target=target,features=list(FEATURES),means=means,scales=scales,coefficients=coefficients,intercept=intercept,
        ranges=[[min(a[j] for a in x),max(a[j] for a in x)] for j in range(2)],
        minute_range=[min(r['expected_minutes'] for r in rows),max(r['expected_minutes'] for r in rows)],
        training_appearances=len(rows),training_games=len(games),training_game_ids=sorted(games),training_sha256=fingerprint(provenance),
        baseline_constant_per60=sum(r['actual'][target] for r in rows)/sum(exposure),
        configuration=dict(distribution='marginal_poisson',alpha=1.,exposure='last5_official_mean_minutes/60',
          conditioning='TOI>0; no participation probability; OT included, SO excluded',
          offset_equivalence='fit count/exposure with sample_weight=exposure; L2 penalty uses sklearn weighted-loss convention'),
        dependencies={n:package_version(n) for n in ('numpy','scipy','scikit-learn')})


def count_distribution(mean,lines):
    if not finite(mean) or mean<0 or mean>50:raise ValueError('Media fuera del alcance numérico')
    probabilities={str(line):float(poisson.sf(math.floor(line),mean)) for line in lines}
    if any(not finite(p) or p<0 or p>1 for p in probabilities.values()):raise ValueError('Probabilidad no válida')
    return dict(mean=mean,probabilities=probabilities,
        interval=dict(lower=int(poisson.ppf(.05,mean)),upper=int(poisson.ppf(.95,mean)),nominal_mass=.9,
                      definition='intervalo central del modelo; cobertura empírica pendiente'))


def predict(model,row,minutes=None):
    target=model['target'];minutes=row['expected_minutes'] if minutes is None else minutes
    if not finite(minutes) or not 0<minutes<=65:raise ValueError('Minutos hipotéticos no válidos')
    if target=='points':
        components={k:predict(m,row,minutes) for k,m in model['components'].items()}
        result=count_distribution(sum(p['mean'] for p in components.values()),TARGETS[target])
        for name in ('baseline_constant','baseline_prior_rate'):
            result[name]=count_distribution(sum(p[name]['mean'] for p in components.values()),TARGETS[target])
        result['extrapolation']=[{**x,'component':k} for k,p in components.items() for x in p['extrapolation']]
        result.update(expected_minutes=minutes,conditional_on_participation=True,confidence=None)
        return result
    x=[row['rates'][target],row['opponent_sog_against60_5v5']]
    if not all(finite(v) and v>=0 for v in x):raise ValueError('Variables ausentes')
    eta=model['intercept']+sum(b*(v-m)/s for b,v,m,s in zip(model['coefficients'],x,model['means'],model['scales']))
    try:mean=math.exp(eta)*minutes/60
    except OverflowError as error:raise ValueError('Predicción no finita') from error
    result=count_distribution(mean,TARGETS[target])
    result['baseline_constant']=count_distribution(model['baseline_constant_per60']*minutes/60,TARGETS[target])
    result['baseline_prior_rate']=count_distribution(row['rates'][target]*minutes/60,TARGETS[target])
    result['extrapolation']=[dict(feature=FEATURES[j],value=v,range=[lo,hi]) for j,(v,(lo,hi)) in enumerate(zip(x,model['ranges'])) if v<lo or v>hi]
    if minutes<model['minute_range'][0] or minutes>model['minute_range'][1]:result['extrapolation'].append(dict(feature='minutes',value=minutes,range=model['minute_range']))
    result.update(expected_minutes=minutes,conditional_on_participation=True,confidence=None)
    return result
