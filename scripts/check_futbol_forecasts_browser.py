"""Render the real dashboard locally for a real PitchAPI fixture."""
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
snap=json.loads((out/"forecasts.json").read_text())
history=json.loads((root/"data/futbol/history.json").read_text())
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
    shutil.copy(out/"forecasts.json",temp/"data"/"futbol"/"forecasts.json")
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
 const tab=[...document.querySelectorAll(".fp-nav button")].find(b=>b.textContent==="Pronósticos");
 if(!tab){document.body.dataset.test="missing-tab";return}
 const labels=[...document.querySelectorAll(".fp-nav button")].map(b=>b.textContent);
 if(!["Contexto y calendario","Rendimiento de equipos","Alineaciones y bajas","Cruce táctico","Jugadores y porteros"].every(title=>labels.includes(title))){document.body.dataset.test="missing-other-tab";return}
 tab.click();
 const verify=setInterval(()=>{
   const scope=document.querySelector(".fb6");
   const totals=[...scope?.querySelectorAll(".fb6-three:first-of-type strong")??[]].slice(0,3);
   if(totals.length===3 && totals.reduce((n,e)=>n+parseInt(e.textContent,10),0)===100 &&
      scope.textContent.includes("Hándicap asiático")&&scope.textContent.includes("Guardado antes del inicio")){
     const lines=[...scope.querySelectorAll('.fb6-total-line')];
     const selects=lines.map(row=>row.querySelector('select'));
     let controls=selects.length===3 && selects.every((select,i)=>select.options.length===(i===0?6:4));
     for(const line of lines){
       const select=line.querySelector('select'),initial=select.value,read=()=>[...line.querySelectorAll('strong')].map(n=>parseInt(n.textContent,10));
       select.value="0";select.dispatchEvent(new Event('change'));
       const low=read();
       select.value=String(select.options.length-1);select.dispatchEvent(new Event('change'));
       const high=read();
       controls=controls&&low[0]+low[1]===100&&high[0]+high[1]===100&&low[0]>high[0];
       select.value=initial;select.dispatchEvent(new Event('change'));
     }
     document.body.dataset.test = controls&&document.documentElement.scrollWidth<=window.innerWidth?"ok":"overflow";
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
            print(f'{w} px: pronóstico con datos reales.')
        run(1200,1480,f"--screenshot={out}/vista-tablet.png")
        assert (out/"vista-tablet.png").stat().st_size>10000
        print("Navegación y pronóstico verificados a 1200 px y 520 px: "+payload[2])
    finally:
        server.terminate()
