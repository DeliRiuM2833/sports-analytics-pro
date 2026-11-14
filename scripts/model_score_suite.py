"""Distribución experimental del marcador final condicionada a no empate."""
import math
import statistics
from collections import Counter
from importlib.metadata import version as package_version

import numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln, i0e, i1e
from scipy.stats import poisson

from model_base import finite
from model_goals import fingerprint

VERSION='nhl-final-score-enriched-v0.2'
FEATURES=('crossed_xg_5v5','rest_advantage','opponent_gsax60_5v5','expected_pp_xg','lineup_points_change')
MIN_TRAIN=60
TAIL_TOL=1e-10
ALPHA=.1
MARKETS=('home_win','home_minus_1_5','home_plus_1_5','away_minus_1_5','away_plus_1_5',
         'total_over_4_5','total_over_5_5','total_over_6_5',
         'home_over_1_5','home_over_2_5','home_over_3_5','away_over_1_5','away_over_2_5','away_over_3_5')


def moments(lh,la):
    if not all(finite(v) and v>0 for v in (lh,la)):raise ValueError('Intensidades no válidas')
    sh,sa=math.sqrt(lh),math.sqrt(la);z=2*sh*sa
    log_tie=-(sh-sa)**2+math.log(float(i0e(z)))
    normalizer=-math.expm1(log_tie)
    if not finite(normalizer) or normalizer<=1e-12:raise ValueError('Normalización no resoluble')
    tie=math.exp(log_tie)
    tie_moment=sh*sa*tie*float(i1e(z)/i0e(z))
    return normalizer,(lh-tie_moment)/normalizer,(la-tie_moment)/normalizer


def objective(parameters,xh,xa,home,away):
    width=xh.shape[1];bh=parameters[:width];ba=parameters[width:]
    eh=xh@bh;ea=xa@ba
    with np.errstate(over='raise',invalid='raise'):
        lh=np.exp(eh);la=np.exp(ea)
    loss=0.;gh=np.zeros(width);ga=np.zeros(width)
    for j,(h,a) in enumerate(zip(home,away)):
        norm,mh,ma=moments(float(lh[j]),float(la[j]))
        loss+=float(lh[j]+la[j]-h*eh[j]-a*ea[j]+gammaln(h+1)+gammaln(a+1)+math.log(norm))
        gh+=(mh-h)*xh[j];ga+=(ma-a)*xa[j]
    n=len(home);loss/=n;gh/=n;ga/=n
    loss+=ALPHA/2*(float(bh[1:]@bh[1:])+float(ba[1:]@ba[1:]))
    gh[1:]+=ALPHA*bh[1:];ga[1:]+=ALPHA*ba[1:]
    return loss,np.concatenate([gh,ga])


def fit(rows,constant=False,*,features=None,minimum=None,version=None):
    names=FEATURES if features is None else tuple(features)
    required=MIN_TRAIN if minimum is None else minimum
    model_version=VERSION if version is None else version
    if len(rows)<required or len({r['game_id'] for r in rows})!=len(rows):raise ValueError('Se requieren '+str(required)+' partidos distintos')
    results=[r['goals'] for r in rows]
    if any(type(g[s]) is not int or g[s]<0 for g in results for s in ('home','away')) or any(g['home']==g['away'] for g in results):raise ValueError('Marcadores finales inválidos')
    wins=Counter('home' if g['home']>g['away'] else 'away' for g in results)
    if min(wins['home'],wins['away'])<5:raise ValueError('Muestra insuficiente en uno de los resultados de ganador')
    values={s:[[] if constant else r['score_x'][s] for r in rows] for s in ('home','away')}
    dims=0 if constant else len(names)
    if any(len(x)!=dims or not all(finite(v) for v in x) for s in values for x in values[s]):raise ValueError('Variables ausentes')
    params={};design={}
    for side in ('home','away'):
        means=[statistics.mean(v[j] for v in values[side]) for j in range(dims)]
        scales=[statistics.pstdev(v[j] for v in values[side]) or 1. for j in range(dims)]
        params[side]=dict(means=means,scales=scales,ranges=[[min(v[j] for v in values[side]),max(v[j] for v in values[side])] for j in range(dims)])
        design[side]=np.array([[1.]+[(v[j]-means[j])/scales[j] for j in range(dims)] for v in values[side]])
    home=np.array([g['home'] for g in results]);away=np.array([g['away'] for g in results])
    initial=np.zeros(2*(dims+1));initial[0]=math.log(float(home.mean()));initial[dims+1]=math.log(float(away.mean()))
    bounds=([(-3.,3.)]+[(-2.,2.)]*dims)*2
    try:
        solved=minimize(objective,initial,args=(design['home'],design['away'],home,away),jac=True,method='L-BFGS-B',bounds=bounds,
                        options=dict(maxiter=2000,ftol=1e-10,gtol=1e-7))
    except (ValueError,OverflowError,FloatingPointError) as error:raise ValueError('Ajuste numérico no disponible') from error
    if not solved.success or not np.isfinite(solved.x).all():raise ValueError('El ajuste no convergió')
    if any(abs(v-lo)<1e-7 or abs(v-hi)<1e-7 for v,(lo,hi) in zip(solved.x,bounds)):raise ValueError('Ajuste en el límite numérico; requiere revisión')
    for j,side in enumerate(('home','away')):params[side]['coefficients']=[float(v) for v in solved.x[j*(dims+1):(j+1)*(dims+1)]]
    provenance=[{k:r.get(k) for k in ('game_id','score_x','goals','sources','input_available_at','label_available_at')} for r in sorted(rows,key=lambda r:r['game_id'])]
    return dict(version=model_version,constant=constant,features=[] if constant else list(names),parameters=params,
        training_games=len(rows),training_game_ids=sorted(r['game_id'] for r in rows),training_sha256=fingerprint(provenance),
        configuration=dict(distribution='poisson_pair_conditioned_on_unequal_scores',alpha=ALPHA,optimizer='L-BFGS-B',bounds=bounds),
        dependencies={n:package_version(n) for n in ('numpy','scipy')})


def distribution(lh,la):
    if not all(finite(v) and .001<=v<=30 for v in (lh,la)):raise ValueError('Intensidades fuera del rango numérico de predicción')
    norm,mh,ma=moments(lh,la)
    k=max(12,math.ceil(max(lh,la)+12*math.sqrt(max(lh,la))+10))
    while (float(poisson.sf(k,lh))+float(poisson.sf(k,la)))/norm>TAIL_TOL:
        k+=8
        if k>256:raise ValueError('Cola del marcador sin cobertura numérica suficiente')
    tail=(float(poisson.sf(k,lh))+float(poisson.sf(k,la)))/norm
    indices=np.arange(k+1);grid=np.outer(poisson.pmf(indices,lh),poisson.pmf(indices,la))/norm
    np.fill_diagonal(grid,0.)
    if not np.isfinite(grid).all() or abs(float(grid.sum())-1)>tail+1e-12:raise ValueError('Masa del marcador incoherente')
    h,a=np.meshgrid(indices,indices,indexing='ij');total=h+a;diff=h-a
    masks=dict(home_win=diff>0,home_minus_1_5=diff>1.5,home_plus_1_5=diff> -1.5,away_minus_1_5=diff< -1.5,away_plus_1_5=diff<1.5)
    for line in (4.5,5.5,6.5):masks['total_over_'+str(line).replace('.','_')]=total>line
    for side,counts in [('home',h),('away',a)]:
        for line in (1.5,2.5,3.5):masks[side+'_over_'+str(line).replace('.','_')]=counts>line
    probabilities={name:float(grid[mask].sum()) for name,mask in masks.items()}
    if any(not 0<=p<=1 for p in probabilities.values()):raise ValueError('Probabilidades no válidas')
    def interval(counts):
        pmf=np.bincount(counts.ravel(),weights=grid.ravel());cdf=np.cumsum(pmf)
        return dict(lower=int(np.searchsorted(cdf,.05)),upper=int(np.searchsorted(cdf,.95)),nominal_mass=.9,
                    definition='intervalo central del modelo; cobertura empírica pendiente')
    return dict(probabilities=probabilities,means=dict(home=mh,away=ma,total=mh+ma),
                intervals=dict(home=interval(h),away=interval(a),total=interval(total)),tail_error_bound=tail)


def predict(model,x):
    rates={};extrapolation=[]
    for side in ('home','away'):
        p=model['parameters'][side];v=[] if model['constant'] else x[side]
        if len(v)!=len(p['means']) or not all(finite(z) for z in v):raise ValueError('Entradas no verificadas')
        eta=p['coefficients'][0]+sum(b*(z-m)/s for b,z,m,s in zip(p['coefficients'][1:],v,p['means'],p['scales']))
        try:rates[side]=math.exp(eta)
        except OverflowError as error:raise ValueError('Predicción no finita') from error
        extrapolation.extend(dict(side=side,feature=model['features'][j],value=z,range=[lo,hi]) for j,(z,(lo,hi)) in enumerate(zip(v,p['ranges'])) if z<lo or z>hi)
    result=distribution(rates['home'],rates['away']);result.update(extrapolation=extrapolation,confidence=None)
    return result


def observed(goals):
    h,a=goals['home'],goals['away'];t=h+a;d=h-a
    out=dict(home_win=int(d>0),home_minus_1_5=int(d>1.5),home_plus_1_5=int(d> -1.5),away_minus_1_5=int(d< -1.5),away_plus_1_5=int(d<1.5))
    for line in (4.5,5.5,6.5):out['total_over_'+str(line).replace('.','_')]=int(t>line)
    for side,g in [('home',h),('away',a)]:
        for line in (1.5,2.5,3.5):out[side+'_over_'+str(line).replace('.','_')]=int(g>line)
    return out
