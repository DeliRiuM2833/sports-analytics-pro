"""Informe de cobertura; no convierte capturas antiguas en datos nuevos."""
import json
from pathlib import Path
from datetime import datetime, timezone
from matchup_metrics import ADVANCED_METRICS, SPECIAL_METRICS

ROOT=Path(__file__).resolve().parents[1]

def main():
    directory=ROOT/'data/nhl'
    a=json.loads((directory/'advanced.json').read_text())
    b=json.loads((directory/'special_teams.json').read_text())
    schedule=json.loads((directory/'schedule.json').read_text())
    now=datetime.now(timezone.utc)
    report={'date':schedule['date'],'checked_at':now.isoformat(),'windows':[], 'pending_incomplete':0}
    for game in schedule['games']:
        gid=str(game['id'])
        started=datetime.fromisoformat(game['startTimeUTC'].replace('Z','+00:00'))<=now
        for side in ['away','home']:
            for period in ['season','last10','last5']:
                ap=a['games'].get(gid,{}).get(side,{}).get('periods',{}).get(period,{})
                bp=b['games'].get(gid,{}).get(side,{}).get('periods',{}).get(period,{})
                expanded=all(k in ap.get('metrics',{}) for k in ADVANCED_METRICS) and all(k in bp.get('metrics',{}) for k in SPECIAL_METRICS)
                same_ids=ap.get('game_ids')==bp.get('game_ids') and isinstance(ap.get('game_ids'),list)
                covered=ap.get('coverage_verified') is True and bp.get('coverage_verified') is True and same_ids
                status='ok' if expanded and covered else 'captura_anterior_o_ausente' if started else 'incompleta'
                report['pending_incomplete']+=int(not started and status!='ok')
                report['windows'].append({'game_id':gid,'side':side,'period':period,'started':started,'status':status,
                    'sample_games':ap.get('sample_games'), 'minutes_5v5':ap.get('sample_minutes'),
                    'minutes_5v4':bp.get('totals',{}).get('5on4_seconds',0)/60 if bp.get('totals') else None,
                    'minutes_4v5':bp.get('totals',{}).get('4on5_seconds',0)/60 if bp.get('totals') else None,
                    'advanced_metrics':{k:ap.get('metrics',{}).get(k) for k in ADVANCED_METRICS},
                    'special_metrics':{k:bp.get('metrics',{}).get(k) for k in SPECIAL_METRICS}})
    target=ROOT/'diagnostics/matchup-data-validation.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    print('Ventanas:',len(report['windows']))
    print('Completas:',sum(w['status']=='ok' for w in report['windows']))
    print('Pendientes con cobertura incompleta:',report['pending_incomplete'])
    print('Capturas anteriores o ausentes:',sum(w['status']=='captura_anterior_o_ausente' for w in report['windows']))
    print('Informe:',target)
    if report['pending_incomplete']:
        print('::warning::La fuente no cubre alguna ventana pendiente. Mantener los avisos y los reintentos.')

if __name__=='__main__':
    main()
