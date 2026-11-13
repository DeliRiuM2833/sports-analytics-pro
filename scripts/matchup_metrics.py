"""Extensiones de matchup; conservar las unidades y la situación de origen."""

ADVANCED_FIELDS = (
    'flurryAdjustedxGoalsFor', 'flurryAdjustedxGoalsAgainst',
    'reboundsFor', 'reboundsAgainst',
    'lowDangerShotsFor', 'lowDangerShotsAgainst',
    'mediumDangerShotsFor', 'mediumDangerShotsAgainst',
)
ADVANCED_METRICS = (
    'flurry_xgf_per60', 'flurry_xga_per60',
    'rebounds_for_per60', 'rebounds_against_per60',
    'low_danger_for_per60', 'low_danger_against_per60',
    'medium_danger_for_per60', 'medium_danger_against_per60',
    'gf_minus_xgf', 'ga_minus_xga',
)
SPECIAL_EXTRA = {
    '5on4': {'goals': 'goalsFor', 'sog': 'shotsOnGoalFor',
             'flurry_xg': 'flurryAdjustedxGoalsFor', 'rebounds': 'reboundsFor'},
    '4on5': {'goals': 'goalsAgainst', 'sog': 'shotsOnGoalAgainst',
             'flurry_xg': 'flurryAdjustedxGoalsAgainst', 'rebounds': 'reboundsAgainst'},
}
SPECIAL_METRICS = (
    'gf_5on4_per60', 'ga_4on5_per60',
    'sog_for_5on4_per60', 'sog_against_4on5_per60',
    'flurry_xgf_5on4_per60', 'flurry_xga_4on5_per60',
    'rebounds_for_5on4_per60', 'rebounds_against_4on5_per60',
    'gf_minus_xgf_5on4', 'ga_minus_xga_4on5',
    'pk_opportunities_per_game', 'penalty_differential_per_game',
)

def ratio(numerator, denominator, scale=1):
    return round(numerator / denominator * scale, 6) if denominator > 0 else None

def advanced_metrics(t):
    seconds=t['iceTime']
    fields = ADVANCED_FIELDS
    values={key: ratio(t[field], seconds, 3600)
            for key, field in zip(ADVANCED_METRICS[:8], fields)}
    values['gf_minus_xgf'] = round(t['goalsFor']-t['xGoalsFor'],6) if seconds > 0 else None
    values['ga_minus_xga'] = round(t['goalsAgainst']-t['xGoalsAgainst'],6) if seconds > 0 else None
    return values

def special_metrics(t, games):
    values={}
    for sit, prefix in [('5on4','for'), ('4on5','against')]:
        sec=t[sit+'_seconds']
        attack=sit=='5on4'
        suffix='gf' if attack else 'ga'
        values[f'{suffix}_{sit}_per60']=ratio(t[sit+'_goals'],sec,3600)
        values[f'sog_{prefix}_{sit}_per60']=ratio(t[sit+'_sog'],sec,3600)
        values[f'flurry_x{suffix}_{sit}_per60']=ratio(t[sit+'_flurry_xg'],sec,3600)
        values[f'rebounds_{prefix}_{sit}_per60']=ratio(t[sit+'_rebounds'],sec,3600)
        values[f'{suffix}_minus_x{suffix}_{sit}']=round(t[sit+'_goals']-t[sit+'_xg'],6) if sec>0 else None
    values['pk_opportunities_per_game']=ratio(t['times_shorthanded'],games)
    values['penalty_differential_per_game']=ratio(t['penalties_drawn']-t['penalties_taken'],games)
    return values

def validate_special_row(v):
    if any(v[key] != int(v[key]) for key in ('goals','sog','rebounds','high_danger')):
        raise ValueError('Contador no entero en equipos especiales')
    if v['goals'] > v['sog']:
        raise ValueError('Goles superiores a tiros a puerta en la misma situación')
    if v['seconds']==0 and any(v[key]>0 for key in v if key!='seconds'):
        raise ValueError('Eventos sin minutos en la misma situación')

def preserve_file(name, result, schedule, path, now):
    # La misma protección se aplica tanto a la ejecución diaria como a la manual.
    from retry_nhl_coverage import preserve_started
    import json
    old=json.loads(path.read_text()) if path.exists() else None
    protected=preserve_started(name,old,result,schedule,now)
    protected['matchup_data_version']=1
    return protected
