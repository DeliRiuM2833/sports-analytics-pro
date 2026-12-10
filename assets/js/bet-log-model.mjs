export const KEY='sap:portfolio-journal:v1';
export const SPORTS={nhl:'NHL',nba:'NBA',football:'Fútbol',other:'Otro'};
export const MARKETS={winner:'Ganador / 1X2',total:'Total del partido',team:'Total de equipo',handicap:'Hándicap',player:'Jugador',corners:'Córners',cards:'Tarjetas',other:'Otro'};
export const STATES={pending:'Pendiente',won:'Ganada',lost:'Perdida',void:'Anulada',adjusted:'Pago ajustado'};
const BOOKS=['real','sim'],KINDS=['single','combo'];
const safe=(n,low,high)=>Number.isSafeInteger(n)&&n>=low&&n<=high;
export const dayOK=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
export const empty=()=>({version:1,banks:{real:null,sim:null},entries:[]});
export function decimalUnits(value,precision){
 const v=String(value).trim(),m=v.match(/^(\d{1,10})(?:[.,](\d+))?$/);
 if(!m||m[2]?.length>precision)throw Error('Usa números sin separador de miles, con coma o punto decimal.');
 return Number(m[1])*10**precision+Number((m[2]||'').padEnd(precision,'0'));
}
const validEntry=e=>e&&typeof e.id==='string'&&/^[a-zA-Z0-9_-]{1,80}$/.test(e.id)&&BOOKS.includes(e.book)&&
 Object.hasOwn(SPORTS,e.sport)&&Object.hasOwn(MARKETS,e.market)&&KINDS.includes(e.kind)&&
 typeof e.selection==='string'&&e.selection.trim()&&e.selection.length<=160&&
 dayOK(e.placed)&&safe(e.stake,1,1e7)&&safe(e.odds,10001,1e7)&&Object.hasOwn(STATES,e.outcome)&&
 (e.outcome==='pending'?e.settled===null:dayOK(e.settled)&&e.settled>=e.placed)&&
 (e.outcome==='adjusted'?safe(e.returned,0,1e10):e.returned===null);
export function validate(data){
 if(data?.version!==1||!Array.isArray(data.entries)||data.entries.length>10000||
    !BOOKS.every(b=>data.banks?.[b]===null||safe(data.banks?.[b],1,1e10)))throw Error('El respaldo no tiene un formato válido.');
 const ids=new Set();
 for(const e of data.entries){
   if(!validEntry(e)||ids.has(e.id))throw Error('Revisa las fechas, los montos, la cuota decimal y el pago recibido.');
   ids.add(e.id);
 }
 return data;
}
export function net(e){
 switch(e.outcome){
  case 'won':return Math.round(e.stake*(e.odds-10000)/10000);
  case 'lost':return -e.stake;
  case 'adjusted':return e.returned-e.stake;
  default:return 0;
 }
}
export function metrics(data,book,sport='all'){
 const b=data.entries.filter(e=>e.book===book&&(sport==='all'||e.sport===sport));
 const closed=b.filter(e=>['won','lost','adjusted'].includes(e.outcome));
 const gain=closed.reduce((n,e)=>n+net(e),0), stake=closed.reduce((n,e)=>n+e.stake,0);
 const made=closed.filter(e=>e.outcome==='won').length,missed=closed.filter(e=>e.outcome==='lost').length;
 const pending=b.filter(e=>e.outcome==='pending').reduce((n,e)=>n+e.stake,0);
 let bank=sport==='all'?data.banks[book]:null, peak=bank, drawdown=bank===null?null:0;
 if(bank!==null){
   const byDay=new Map();
   for(const e of closed)byDay.set(e.settled,(byDay.get(e.settled)??0)+net(e));
   for(const day of [...byDay.keys()].sort()){
     bank+=byDay.get(day);peak=Math.max(peak,bank);drawdown=Math.max(drawdown,(peak-bank)/peak);
   }
 }
 return {gain,stake,roi:stake?gain/stake:null,hit:made+missed?made/(made+missed):null,
  made,missed, pending,closed:closed.length,voids:b.filter(e=>e.outcome==='void').length,bank,drawdown,
  bankReturn:bank===null?null:gain/data.banks[book]};
}
export function mergeBackup(current,incoming){
 validate(current);validate(incoming);
 const seen=new Map(current.entries.map(e=>[e.id,true]));
 const added=incoming.entries.filter(e=>!seen.has(e.id));
 const result={...current,banks:Object.fromEntries(BOOKS.map(b=>[b,current.banks[b]??incoming.banks[b]])),entries:[...current.entries,...added]};
 return {data:validate(result),added:added.length,kept:incoming.entries.length-added.length};
}
