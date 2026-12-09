import unittest
from copy import deepcopy
from scripts.update_futbol_context import CODES, verify, normalize

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.match={'id':'1','competitions':[{
            'date':'2026-12-09T02:30Z',
            'status':{'type':{'name':'STATUS_SCHEDULED','state':'pre','completed':False}},
            'competitors':[
                {'homeAway':'home','team':{'id':'1','displayName':'A','logo':'https://a.espncdn.com/i/teamlogos/soccer/500/1.png'},'score':'0'},
                {'homeAway':'away','team':{'id':'2','displayName':'B','logo':'https://not.example/b.png'},'score':'0'}
            ],
        }]}
        entry={'source_ok':True,'games':[normalize(self.match)],'standings':[{}],'failed_days':[]}
        self.data={'schema_version':1,'updated_at':'2026-12-09T00:00Z',
                   'competitions':{c:deepcopy(entry) for c in CODES}}

    def test_prematch_score_is_not_a_result(self):
        g=normalize(self.match)
        self.assertIsNone(g['home']['score'])
        self.assertIsNotNone(g['home']['crest'])
        self.assertIsNone(g['away']['crest'])

    def test_validates_all_nine(self):
        self.assertEqual(len(verify(self.data)),9)
        self.data['competitions'].pop('usa.1')
        with self.assertRaises(ValueError): verify(self.data)

    def test_rejects_empty_and_duplicate_fixtures(self):
        c=self.data['competitions']['eng.1']
        c['games']*=2
        with self.assertRaisesRegex(ValueError,'duplicados'): verify(self.data)
        c['games']=[]
        with self.assertRaisesRegex(ValueError,'calendario'): verify(self.data)
