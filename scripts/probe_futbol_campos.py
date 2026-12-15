"""Sonda acotada PitchAPI: lista solo nombres de campos (sin valores sensibles).

Confirma si existen árbitro (antes y después del partido), pases, faltas,
tarjetas y posesión % clásica en 2-3 partidos. No imprime la clave.
"""
import json, os, re, sys
from urllib.request import Request, build_opener
from urllib.error import HTTPError

BASE = "https://api.pitchapi.dev/v1"
KEY = os.environ.get("PITCHAPI_KEY", "").strip()
calls = 0

def get(path):
    global calls
    calls += 1
    if calls > 30:
        raise RuntimeError("límite de sonda")
    req = Request(BASE + path, headers={"X-API-KEY": KEY, "Accept": "application/json"})
    with build_opener().open(req, timeout=20) as r:
        return json.load(r).get("data", {})

def keys(obj, prefix="", depth=0, out=None):
    out = out if out is not None else set()
    if depth > 4:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{prefix}.{k}" if prefix else k
            out.add(p)
            keys(v, p, depth + 1, out)
    elif isinstance(obj, list) and obj:
        keys(obj[0], prefix + "[]", depth + 1, out)
    return out

def stat_items(d):
    items = []
    for p in d.get("periods", []):
        for g in p.get("groups", []):
            for it in g.get("items", []):
                items.append((str(p.get("period")), str(g.get("title") or g.get("key")),
                              str(it.get("key")), str(it.get("title")),
                              str(it.get("format_type"))))
    return sorted(set(items))

def main():
    if not KEY:
        print("Falta PITCHAPI_KEY"); return 2
    leagues = get("/leagues").get("leagues", [])
    prem = [l for l in leagues if "premier" in str(l.get("name", "")).lower()]
    if not prem:
        print("Sin Premier en catálogo:", [l.get("name") for l in leagues][:10]); return 1
    lid = prem[0]["id"]
    played = get(f"/leagues/{lid}/matches?status=played").get("matches", [])
    upcoming = get(f"/leagues/{lid}/matches?status=upcoming").get("matches", [])
    print("jugados:", len(played), "próximos:", len(upcoming))
    if played:
        print("campos partido jugado:", sorted(played[0].keys()))
    if upcoming:
        print("campos partido próximo:", sorted(upcoming[0].keys()))
        print("árbitro en próximo (listado):", repr(upcoming[0].get("referee"))[:80])
    for label, m in [("jugado", played[0] if played else None),
                     ("próximo", upcoming[0] if upcoming else None)]:
        if not m:
            continue
        mid = m["id"]
        print(f"\n=== {label} {mid} estado={m.get('status')} ===")
        try:
            d = get(f"/matches/{mid}")
            print("resumen claves:", sorted(keys(d)))
            print("árbitro resumen:", repr(d.get("referee"))[:120])
        except Exception as e:
            print("resumen error:", type(e).__name__, getattr(e, "code", ""))
        if label == "jugado":
            for ep in ("stats", "advanced", "events", "players"):
                try:
                    d = get(f"/matches/{mid}/{ep}")
                    print(f"-- {ep} claves:", sorted(keys(d))[:120])
                    if ep == "stats":
                        for it in stat_items(d):
                            print("   stat:", it)
                    if ep == "events":
                        evs = d.get("events", d if isinstance(d, list) else [])
                        types = sorted({str(e.get("event_type") or e.get("type")) for e in evs if isinstance(e, dict)})
                        print("   tipos evento:", types, "total:", len(evs))
                except Exception as e:
                    print(f"-- {ep} error:", type(e).__name__, getattr(e, "code", ""))
    print("\nllamadas:", calls)
    return 0

if __name__ == "__main__":
    sys.exit(main())
