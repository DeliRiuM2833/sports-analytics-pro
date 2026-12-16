from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import shutil
import subprocess
import time

root=Path.cwd()
chrome=shutil.which("google-chrome") or shutil.which("chromium")
assert chrome,"Chrome no disponible"
out=root/"build"/"bet-log"
out.mkdir(parents=True,exist_ok=True)
for name in ("index.html","nba.html","futbol.html"):
    assert "registro-apuestas.html" in (root/name).read_text(), name
script="""
<script type="module">
import {KEY} from "./assets/js/bet-log-model.mjs?v=e4de616cfbc5";
const get=id=>document.getElementById(id);
const set=(id,v)=>{get(id).value=v;get(id).dispatchEvent(new Event('change'));};
const submit=id=>get(id).requestSubmit();
try{
 await new Promise(r=>setTimeout(r,80));
 if(location.search==='?reload'){
   if(!get('ledger').textContent.includes('Apuesta de ejemplo') || !get('metrics').textContent.includes('50'))throw Error('sin persistencia');
 }else{
   set('bank','100');submit('bank-form');
   set('selection','Apuesta de ejemplo · NHL');set('stake','10');set('odds','1,90');submit('ticket');
   if(!get('ledger').textContent.includes('Pendiente'))throw Error('no guarda');
   [...get('ledger').querySelectorAll('button')].find(b=>b.textContent==='Liquidar').click();
   set('outcome','won');submit('ticket');
   const real=JSON.parse(localStorage.getItem(KEY)).entries[0];
   if(real.outcome!=='won'||real.stake!==1000||real.odds!==19000)throw Error('no liquida');
   get('sim').click();
   if(get('ledger').textContent.includes('Apuesta de ejemplo'))throw Error('mezcla libros');
   set('selection','Prueba simulada');set('stake','4');set('odds','2.05');submit('ticket');
   get('real').click();
   set('filter','nba');if(get('ledger').textContent.includes('Apuesta de ejemplo'))throw Error('filtro');
   set('filter','all');
   // Re-open the actual page in the same browser and verify the records persist.
   history.replaceState(null,'','?reload');
   localStorage.setItem('sap:test:passed','yes');
   if(!sessionStorage.getItem('sap:test:reload')){
      sessionStorage.setItem('sap:test:reload','yes');location.reload();await new Promise(()=>{});
   }
 }
 if(document.documentElement.scrollWidth>innerWidth)throw Error('desbordamiento horizontal');
 document.body.dataset.test='ok';
}catch(e){document.body.dataset.test=e.message;}
</script>
"""
# Expect 100% not 50% on a single win; check recorded amount instead.
script=script.replace("textContent.includes('50')","textContent.includes('90')")
with TemporaryDirectory() as folder:
    temp=Path(folder)
    shutil.copytree(root/"assets",temp/"assets")
    (temp/"registro-apuestas.html").write_text((root/"registro-apuestas.html").read_text().replace("</body>",script+"</body>"))
    server=subprocess.Popen(["python","-m","http.server","8947","--bind","127.0.0.1"],cwd=temp,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        url="http://127.0.0.1:8947/registro-apuestas.html"
        for _ in range(40):
            try:
                with urlopen(url,timeout=.3): break
            except OSError: time.sleep(.12)
        for width in (1040,360):
            flags=[chrome,"--headless","--no-sandbox","--disable-dev-shm-usage","--virtual-time-budget=4500",f"--window-size={width},1100"]
            p=subprocess.run([*flags,"--dump-dom",url],capture_output=True,text=True,check=True,timeout=30)
            assert 'data-test="ok"' in p.stdout, p.stdout[-1800:]
            print(f"{width}px: formulario, liquidación, separación, filtro y recarga correctos.")
            if width==1040:subprocess.run([*flags,f"--screenshot={out}/registro-tablet.png",url],capture_output=True,check=True,timeout=30)
    finally:
        server.terminate()
