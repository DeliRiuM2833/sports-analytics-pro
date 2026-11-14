"""Synthetic UI fixture. Never written under data/nhl or treated as a review."""
import hashlib
import json
from pathlib import Path
from test_decisions import fixture
from decision_center import build


def make_fixture():
    args=fixture();data=build(**args)
    sources=dict(schedule=args['schedule'],model_core_score_status=args['states']['core'],model_suite_status=None,
                 model_suite_checks=args['checks'],model_suite_reviews=args['reviews'])
    data['source_files']={k:dict(sha256=hashlib.sha256(json.dumps(v).encode()).hexdigest()) if v else None for k,v in sources.items()}
    data['source_fingerprint']='d'*64
    sources['model_decisions_checks']=dict(status='passed',source_fingerprint='d'*64)
    sources['model_decisions']=data
    view=dict(data=data,core=sources['model_core_score_status'],suite=None,checks=sources['model_suite_checks'],
              reviews=sources['model_suite_reviews'],decision_checks=sources['model_decisions_checks'],sources_match=True)
    return dict(clock=args['now'].isoformat(),sources=sources,view=view,schedule=args['schedule'])


if __name__=='__main__':
    path=Path(__file__).resolve().parents[1]/'diagnostics/decision-test-fixture.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(make_fixture()))
