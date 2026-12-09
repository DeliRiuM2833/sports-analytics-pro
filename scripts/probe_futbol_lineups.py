"""Inspect the approved PitchAPI match payload without publishing data."""
import json, os
from pathlib import Path
from datetime import datetime,timezone,timedelta
from probe_futbol_pitchapi import http_api,kickoff,ident,APIError
root=Path('data/futbol')
def load(name): return json.loads((root/name).read_text())
def instant(s): return kickoff({'time_utc':s})
get=http_api(os.environ['PITCHAPI_KEY'],max_calls=55)
ctx=load('context.json')['competitions']; hist=load('history.json')['competitions']
now=datetime.now(timezone.utc)
def keys(o): return sorted(o) if isinstance(o,dict) else str(type(o).__name__)
def describe(raw):
    x={}
    for k,v in raw.items():
        if isinstance(v,dict):
            x[k]=dict(keys=keys(v),confirmed=v.get('confirmed'), formation=v.get('formation'))
            for sk,lst in v.items():
                if isinstance(lst,list): x[k][sk]=[len(lst),keys(lst[0]) if lst else []]
        elif isinstance(v,list):
            x[k]=[len(v), keys(v[0]) if v else []]
        else: x[k] = type(v).__name__
    return x
for code,h in hist.items():
    fixture_rows=ctx[code]['games']
    provider=[]
    catalog_keys=[]
    try:
      doc=get('/leagues/'+h['league_id']+'/matches')
      provider=doc['matches']; catalog_keys=keys(doc)
    except (APIError,KeyError,TypeError): pass
    provbyid={m['id']:m for m in provider if isinstance(m,dict) and ident(m.get('id'),'m')}
    active=[m for m in provider if isinstance(m,dict) and kickoff(m) and timedelta(0)<kickoff(m)-now<timedelta(hours=60)]
    recent=sorted(((i,g) for i,g in h['events'].items() if g['status']=='verified'),key=lambda x:x[1]['start'],reverse=True)
    targets=[]
    for g in sorted(fixture_rows,key=lambda g:g['start']):
        stamp=instant(g['start'])
        if not stamp or g['state']!='pre' or not timedelta(0)<stamp-now<timedelta(hours=60):continue
        ids=(h['teams'].get(g['home']['id']),h['teams'].get(g['away']['id']))
        same=[m for m in active if isinstance(m.get('home_team'),dict) and isinstance(m.get('away_team'),dict) and (m['home_team']['id'],m['away_team']['id'])==ids and abs(kickoff(m)-stamp)<=timedelta(minutes=30)]
        if len(same)==1: targets.append(('pre',same[0]['id']))
    print(json.dumps({'code':code,'all':len(provider),'near':len(active),'matches_joined':len(targets),'future_statuses':list(sorted({str(m.get('status')) for m in active})),'catalog_keys':catalog_keys,'sample':keys(provider[0]) if provider else []}))
    for mode,i in targets[:2]+[('post',recent[0][0])]:
        try:
            x=get('/matches/'+i+'/lineups')
            print(json.dumps({'code':code,'mode':mode,'shape':describe(x)}))
            if mode=='pre' or code=='eng.1':
                x=get('/matches/'+i)
                print(json.dumps({'code':code,'mode':'match','shape':describe(x)}))
        except (APIError,KeyError,TypeError,AttributeError) as e: print(json.dumps({'code':code,'mode':mode,'error':str(e)}))
