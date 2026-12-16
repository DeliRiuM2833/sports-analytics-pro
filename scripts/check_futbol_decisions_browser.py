"""Exercise the private decision center using an existing pregame snapshot."""
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

root=Path.cwd()
out=root/"build/futbol"
ctx=json.loads((root/"data/futbol/context.json").read_text())
out.mkdir(parents=True, exist_ok=True)
snap=json.loads((root/"data/futbol/forecasts.json").read_text())
codes=list(ctx["competitions"])
chosen=None
options=[]
for code in codes:
    for g in ctx["competitions"][code]["games"]:
        matches=[r for r in snap["forecasts"].values() if r["competition"]==code and r["game_id"]==str(g["id"]) and datetime.fromisoformat(r["start"])==datetime.fromisoformat(g["start"])]
        if matches:
            minimum=min(matches[0]["sample"][side] for side in ("home","away"))
            options.append((-minimum,g["start"],code,g))
assert options, "No se halló un ejemplo de pronóstico real con al menos 3 partidos por equipo."
score, _, code, g=min(options,key=lambda row:row[:3])
print("Historial: ambos equipos " + str(-score) + " partidos o mejor.")
chrome=shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
assert chrome, "No se encontró Chrome"
with TemporaryDirectory() as temp:
    temp=Path(temp)
    shutil.copytree(root/"assets",temp/"assets")
    shutil.copytree(root/"data"/"futbol",temp/"data"/"futbol")
    script="""
<script type="module">
import {localDay} from "./assets/js/futbol/context.mjs?v=4a364ea5c2f9";
const [idx,target,game,days0,dateOf] = PAYLOAD;
const days=[...new Set(days0.map(localDay))].sort();
const desired=days.indexOf(localDay(dateOf));
let busy=false;
const timer=setInterval(async()=>{
 if(busy)return;
 const buttons=[...document.querySelectorAll("#competitions button")];
 if(!buttons.length)return;
 busy=true; clearInterval(timer);
 buttons[idx].click();
 let curr=days.findIndex(s=>s>=target);
 if(curr<0)curr=days.length-1;
 while(curr<desired){document.querySelector("#next").click();curr++}
 while(curr>desired){document.querySelector("#prev").click();curr--}
 const pick=[...document.querySelectorAll("#games button")].find(b=>b.querySelector("strong")?.textContent===game);
 if(!pick){document.body.dataset.test="missing-match";return}
 pick.click();
 const tab=[...document.querySelectorAll(".fp-nav button")].find(b=>b.textContent==="Centro de decisiones");
 if(!tab){document.body.dataset.test="missing-tab";return}
 const labels=[...document.querySelectorAll(".fp-nav button")].map(b=>b.textContent);
 if(!["Contexto y calendario","Rendimiento de equipos","Alineaciones y bajas","Cruce táctico","Jugadores y porteros","Pronósticos"].every(title=>labels.includes(title))){document.body.dataset.test="missing-other-tab";return}
 tab.click();
 const verify=setInterval(()=>{
   const scope=document.querySelector(".fb7");
   const nums=()=>[...scope?.querySelectorAll(".fb7-metric strong")??[]].map(e=>parseInt(e.textContent,10));
   if(nums().length!==3)return;
   clearInterval(verify);
   const market=k=>scope.querySelector('[data-market="'+k+'"]').click();
   const choose=(k,v)=>{const s=scope.querySelector('[data-series="'+k+'"]');s.value=v;s.dispatchEvent(new Event('change'));};
   const sum=a=>a.reduce((s,n)=>s+n,0);
   let ok=sum(nums())===100 && scope.textContent.includes("Sin jugada") &&
     scope.textContent.includes("Guardado antes del inicio") && scope.textContent.includes("Muestra de xG");
   market('match');
   const global=scope.querySelector('[data-series=match]');
   ok=ok && global?.options.length===6 && sum(nums())===100;
   choose('match','0');const lower=nums()[0];choose('match','5');ok=ok&&sum(nums())===100&&lower>nums()[0];
   market('teams');
   ok=ok && [...scope.querySelectorAll('select')].every(x=>x.options.length===4) && nums().length===4;
   choose('home','0');choose('away','3');ok=ok&&sum(nums().slice(0,2))===100&&sum(nums().slice(2))===100;
   market('handicap');ok=ok&&sum(nums())===100&&scope.textContent.includes("−1,5");
   market('btts');ok=ok&&sum(nums())===100;
   market('unavailable');ok=ok&&nums().length===0&&scope.textContent.includes("Sin pronóstico");
   market('winner');
   const overflow=document.documentElement.scrollWidth>window.innerWidth;
   const wide=[...document.querySelectorAll("body *")].map(e=>{const r=e.getBoundingClientRect();return [Math.round(r.right),e.tagName.toLowerCase()+(e.className&&typeof e.className==="string"?"."+e.className.trim().split(/\\s+/).join("."):""),Math.round(r.width)]}).filter(x=>x[0]>window.innerWidth).sort((a,b)=>b[0]-a[0]).slice(0,5);
   document.body.dataset.diag="controls="+(ok?"ok":"fail")+" scrollWidth="+document.documentElement.scrollWidth+" innerWidth="+window.innerWidth+" wide="+wide.map(x=>x[1]+" right="+x[0]+" w="+x[2]).join(" | ");
   document.body.dataset.test=ok&&!overflow?"ok":(!ok&&overflow?"controls+overflow":(!ok?"controls":"overflow"));
   scope.scrollIntoView({block:"start"});
 },50);
},50);
</script>
"""
    payload=[codes.index(code),ctx["date"],g["home"]["name"]+" vs. "+g["away"]["name"],[x["start"] for x in ctx["competitions"][code]["games"] if x.get("start") and not x.get("dateTBD")],g["start"]]
    html=(root/"futbol.html").read_text().replace("</body>",script.replace("PAYLOAD",json.dumps(payload).replace("<","\\u003c"))+"</body>")
    (temp/"futbol.html").write_text(html)
    server=subprocess.Popen(["python","-m","http.server","8935","--bind","127.0.0.1"],cwd=temp,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        url="http://127.0.0.1:8935/futbol.html"
        for _ in range(30):
            try:
                with urlopen(url,timeout=.3): break
            except OSError: time.sleep(.15)
        def run(w,h,*flags):
            return subprocess.run([chrome,"--headless","--no-sandbox","--disable-dev-shm-usage","--virtual-time-budget=8500",f"--window-size={w},{h}",*flags,url],capture_output=True,text=True,check=True,timeout=30).stdout
        for w,h in [(1200,1480),(520,1680)]:
            dom=run(w,h,"--dump-dom")
            if 'data-test="ok"' not in dom:
                import re
                state = re.search(r'data-test="([^"]*)"', dom)
                diag = re.search(r'data-diag="([^"]*)"', dom)
                print(f"::error title=check_futbol_decisions::{w}px data-test={state.group(1) if state else 'sin-marcar'} {diag.group(1) if diag else 'sin-diag'} partido={payload[2]}")
            assert 'data-test="ok"' in dom, f"La ficha no se verificó en {w}: "+str([x for x in ("missing-match","missing-tab","overflow") if x in dom])
            print(f'{w} px: pronóstico con datos reales.')
        run(1200,1480,f"--screenshot={out}/centro-tablet.png")
        assert (out/"centro-tablet.png").stat().st_size>10000
        print("Navegación y pronóstico verificados a 1200 px y 520 px: "+payload[2])
    finally:
        server.terminate()
