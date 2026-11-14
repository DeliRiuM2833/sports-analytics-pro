"""Marcador coherente de contexto/5v5: no requiere plantillas ni porteros."""
import copy

import model_score_suite as engine

VERSION='nhl-final-score-context-5v5-v0.1'
FEATURES=('crossed_xg_5v5','rest_advantage')
MIN_TRAIN=40
SCOPE='official_final_score_including_ot_so'
predict=engine.predict
observed=engine.observed


def row_from_goals(row):
    return {**copy.deepcopy(row),'score_x':{s:list(row['x_goals'][s]) for s in ('home','away')},'definition':SCOPE}


def without_rest(row):
    # Ablación del descanso, no imputación de una variable ausente.
    return {**row,'score_x':{s:[row['score_x'][s][0],0.] for s in ('home','away')}}


def fit(rows):
    models={}
    for role,source,constant in [('model',rows,False),('constant',rows,True),('xg_only',[without_rest(r) for r in rows],False)]:
        model=engine.fit(source,constant=constant,features=FEATURES,minimum=MIN_TRAIN,version=VERSION)
        model.update(role=role,scope=SCOPE);models[role]=model
    return models


def forecast(models,row,scenarios=True):
    result=dict(prediction=predict(models['model'],row['score_x']),
        refs=dict(constant=predict(models['constant'],row['score_x']),xg_only=predict(models['xg_only'],without_rest(row)['score_x'])),scenarios=[])
    if scenarios:
        for side,other in [('home','away'),('away','home')]:
            for delta in (-.25,.25):
                x=copy.deepcopy(row['score_x']);x[side][0]+=delta
                if x[side][0]<0:continue
                try:
                    alternate=predict(models['model'],x)
                    result['scenarios'].append(dict(kind='crossed_xg_5v5',side=side,input_delta=delta,
                        probability_delta_home_win=alternate['probabilities']['home_win']-result['prediction']['probabilities']['home_win'],
                        total_mean_delta=alternate['means']['total']-result['prediction']['means']['total'],extrapolation=alternate['extrapolation']))
                except ValueError as error:result['scenarios'].append(dict(kind='crossed_xg_5v5',side=side,input_delta=delta,pending=str(error)))
        result['scenario_definition']='Sensibilidad hipotética del cruce xG, no efecto causal. Porteros, bajas y alineaciones no son variables de esta versión.'
    return result
