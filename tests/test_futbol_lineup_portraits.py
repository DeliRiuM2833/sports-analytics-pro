import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from enrich_futbol_portraits import approved,enrich

URL="https://cdn.pitchapi.dev/images/players/"+"a"*64+".webp"

class PhotoTests(unittest.TestCase):
    def test_exact_https_provider_and_path(self):
        self.assertTrue(approved(URL))
        for u in (URL+'?token=no',URL.replace('https:', 'http:'),URL.replace('.dev/','.dev.example/'),
                  URL.replace('cdn.pitchapi.dev','bad@cdn.pitchapi.dev'),URL+'#section','javascript:alert(7)'):
            self.assertFalse(approved(u))
    def test_dedup_identity_and_fallback(self):
        lineup={"phase":"pre","kickoff":"2026-12-09T20:00Z","home":{"starters":[{"id":"p_Y","name":"Álex Ruiz"},{"id":"p_Z","name":"P. Marín"}]},
                "away":{"starters":[{"id":"p_Y","name":"Álex Ruiz"}]}}
        data={"competitions":{"k":{"games":{"x":lineup}}}}
        calls=[]
        def get(path):
            calls.append(path)
            return {"id":path.split("/")[-1],"name":"Alex Ruiz" if path.endswith("Y") else "Persona distinta","image_url":URL}
        self.assertEqual(enrich(get,data,2),(2,1))
        self.assertEqual(sorted(calls),["/players/p_Y","/players/p_Z"])
        self.assertEqual(data["portraits"],{"p_Y":URL})
