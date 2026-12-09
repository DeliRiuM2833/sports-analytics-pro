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
snap=json.loads((out/"lineups.json").read_text())
codes=list(ctx["competitions"])
chosen=None
for code in ("uefa.champions","esp.1","uefa.europa","uefa.europa.conf",*codes):
    group=snap["competitions"][code]["games"]
    possible=[g for g in ctx["competitions"][code]["games"] if g["id"] in group and group[g["id"]]["phase"]=="pre" and all(group[g["id"]][s]["status"]=="projected" for s in ("home","away"))]
    if possible:
        chosen=[code,possible[0]];break
assert chosen, "No se halló un ejemplo proyectado real"
code,g=chosen
row=snap["competitions"][code]["games"][g["id"]]
assert all(len({p['slot'] for p in row[s]['starters'] if p['slot'] is not None})==11 for s in ('home','away'))
chrome=shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
assert chrome, "No se encontró Chrome"
with TemporaryDirectory() as temp:
    temp=Path(temp)
    shutil.copytree(root/"assets",temp/"assets")
    shutil.copytree(root/"data"/"futbol",temp/"data"/"futbol")
    shutil.copy(out/"lineups.json",temp/"data"/"futbol"/"lineups.json")
    script="""
<script type="module">
import {localDay} from "./assets/js/futbol/context.mjs";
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
 const tab=[...document.querySelectorAll(".fp-nav button")].find(b=>b.textContent==="Alineaciones y bajas");
 if(!tab){document.body.dataset.test="missing-tab";return}
 tab.click();
 const verify=setInterval(()=>{
   const scope=document.querySelector(".lu-block");
   if(scope?.querySelectorAll(".lu-shirt").length===22 && scope.textContent.includes("Proyectado")&&scope.textContent.includes("Sin datos de bajas")){
     const loaded=[...scope.querySelectorAll(".lu-portrait")].filter(img=>img.complete&&img.naturalWidth>0).length;
     if(loaded<10)return;
     document.body.dataset.loadedPortraits=String(loaded);
     document.body.dataset.test = document.documentElement.scrollWidth <= window.innerWidth ? "ok" : "overflow";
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
            count=dom.split('data-loaded-portraits="',1)[1].split('"',1)[0]
            print(f'{w} px: {count} fotos cargadas.')
        run(1200,1480,f"--screenshot={out}/vista-tablet.png")
        assert (out/"vista-tablet.png").stat().st_size>10000
        print("Navegación y cancha verificadas a 1200 px y 520 px: "+payload[2])
    finally:
        server.terminate()
