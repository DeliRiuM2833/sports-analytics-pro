"""Render the real dashboard locally for a real PitchAPI fixture."""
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
snap=json.loads((out/"player-form.json").read_text())
history=json.loads((root/"data/futbol/history.json").read_text())
codes=list(ctx["competitions"])
chosen=None
options=[]
for code in codes:
    for g in ctx["competitions"][code]["games"]:
        match=snap["test_fixtures"].get(code,{}).get(g["id"])
        if not match:continue
        minimum=min(match.values())
        if minimum>=3:
            options.append((-minimum,g["start"],code,g))
assert options, "No se halló un ejemplo de jugadores real con al menos 3 partidos por equipo."
score, _, code, g=min(options,key=lambda row:row[:3])
print("Últimos cinco: ambos equipos " + str(-score) + "/5 o mejor.")
chrome=shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
assert chrome, "No se encontró Chrome"
with TemporaryDirectory() as temp:
    temp=Path(temp)
    shutil.copytree(root/"assets",temp/"assets")
    shutil.copytree(root/"data"/"futbol",temp/"data"/"futbol")
    shutil.copy(out/"player-form.json",temp/"data"/"futbol"/"player-form.json")
    script="""
<script type="module">
import {localDay} from "./assets/js/futbol/context.mjs?v=7a61f4b20a98";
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
 const tab=[...document.querySelectorAll(".fp-nav button")].find(b=>b.textContent==="Jugadores y porteros");
 if(!tab){document.body.dataset.test="missing-tab";return}
 const labels=[...document.querySelectorAll(".fp-nav button")].map(b=>b.textContent);
 if(!["Contexto y calendario","Rendimiento de equipos","Alineaciones y bajas","Cruce táctico","Jugadores y porteros"].every(title=>labels.includes(title))){document.body.dataset.test="missing-other-tab";return}
 tab.click();
 const verify=setInterval(()=>{
   const scope=document.querySelector(".fpl-block");
   if(scope?.querySelectorAll(".fpl-keeper .fpl-name").length===2 &&
      scope.querySelector('.fpl-select select')?.options.length>3 &&
      [...scope.querySelectorAll(".fpl-card .fpl-metric strong")].some(el=>el.textContent!=="Sin datos")){
     const visitor=[...scope.querySelectorAll('.fpl-teams button')].find(b=>b.textContent==="Visitante");
     visitor.click();
     const filtered=document.querySelector('.fpl-select select');
     const visitorOnly=filtered&&[...filtered.options].every(o=>o.textContent.includes(game.split(" vs. ").at(-1)));
     const both=[...document.querySelectorAll('.fpl-teams button')].find(b=>b.textContent==="Ambos");
     both.click();
     document.body.dataset.test = visitorOnly&&document.documentElement.scrollWidth<=window.innerWidth?"ok":"overflow";
     clearInterval(verify);
   }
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
            assert 'data-test="ok"' in dom, f"La ficha no se verificó en {w}: "+str([x for x in ("missing-match","missing-tab","overflow") if x in dom])
            print(f'{w} px: ficha de jugadores y porteros con datos reales.')
        run(1200,1480,f"--screenshot={out}/vista-tablet.png")
        assert (out/"vista-tablet.png").stat().st_size>10000
        print("Navegación, filtro y ficha verificados a 1200 px y 520 px: "+payload[2])
    finally:
        server.terminate()
