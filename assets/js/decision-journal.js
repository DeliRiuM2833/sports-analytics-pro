// Manual accounting only. It cannot approve or evaluate B6 models.
export const JOURNAL_KEY = 'sap:nhl:decision-journal:v1';
const finite = x => typeof x === 'number' && Number.isFinite(x);
export function emptyJournal() {
  return {version:1, initial_bank:null, daily_cap_pct:null, entries:[], settlements:[]};
}
export function validateJournal(data) {
  if (!data || data.version!==1 || !Array.isArray(data.entries) || !Array.isArray(data.settlements) ||
      !(data.initial_bank===null || finite(data.initial_bank)&&data.initial_bank>0) ||
      !(data.daily_cap_pct===null || finite(data.daily_cap_pct)&&data.daily_cap_pct>0&&data.daily_cap_pct<=100)) throw Error('Formato del registro manual no válido');
  const ids=new Set();
  for (const e of data.entries) {
    if (!e || typeof e.id!=='string' || ids.has(e.id) || !/^\d{4}-\d{2}-\d{2}$/.test(e.date) ||
        !Number.isFinite(Date.parse(e.created_at)) || typeof e.selection!=='string' || !e.selection.trim() || e.selection.length>300 ||
        !finite(e.amount) || e.amount<=0 || !finite(e.odds) || e.odds<=1 || !['single','combo'].includes(e.kind) ||
        !Array.isArray(e.game_ids) || e.game_ids.some(id=>!/^\d+$/.test(id)) || new Set(e.game_ids).size!==e.game_ids.length ||
        e.source!=='manual' || !(e.model_version===null || typeof e.model_version==='string')) throw Error('Entrada manual no válida o duplicada');
    ids.add(e.id);
  }
  const settled=new Set();
  for (const s of data.settlements) {
    if (!s || !ids.has(s.entry_id) || settled.has(s.entry_id) || !Number.isFinite(Date.parse(s.settled_at)) ||
        !['won','lost','void','dnp'].includes(s.result) ||
        Date.parse(s.settled_at)<Date.parse(data.entries.find(e=>e.id===s.entry_id).created_at)) throw Error('Liquidación manual no válida');
    settled.add(s.entry_id);
  }
  return data;
}
export function addEntry(data, entry) {
  return validateJournal({...data, entries:[...data.entries,entry]});
}
export function settleEntry(data, entryId, result, stamp) {
  // A settlement is appended; original entry and earlier settlements are immutable.
  return validateJournal({...data, settlements:[...data.settlements,{entry_id:entryId,result,settled_at:stamp}]});
}
export function journalMetrics(data, selectedDate) {
  validateJournal(data);
  const settlements=new Map(data.settlements.map(s=>[s.entry_id,s]));
  const active=data.entries.filter(e=>!settlements.has(e.id));
  const dayEntries=active.filter(e=>e.date===selectedDate);
  const profit=e=>{const result=settlements.get(e.id)?.result;return result==='won'?e.amount*(e.odds-1):result==='lost'?-e.amount:0;};
  const settled=data.entries.filter(e=>['won','lost'].includes(settlements.get(e.id)?.result));
  const totalStaked=settled.reduce((n,e)=>n+e.amount,0),net=settled.reduce((n,e)=>n+profit(e),0);
  let balance=data.initial_bank,peak=balance,drawdown=balance===null?null:0;
  if (balance!==null) for (const s of [...data.settlements].sort((a,b)=>a.settled_at.localeCompare(b.settled_at))) {
    balance+=profit(data.entries.find(e=>e.id===s.entry_id));peak=Math.max(peak,balance);
    drawdown=Math.max(drawdown,(peak-balance)/peak);
  }
  const exposure=active.reduce((n,e)=>n+e.amount,0),dailyExposure=dayEntries.reduce((n,e)=>n+e.amount,0);
  const games={};
  for (const e of active) for (const gid of e.game_ids) games[gid]=(games[gid]||0)+e.amount;
  return {entries:data.entries.length, settled:settled.length, net, total_staked:totalStaked, balance,
    yield:totalStaked>0?net/totalStaked:null,roi:data.initial_bank===null?null:net/data.initial_bank,
    max_drawdown:drawdown,exposure,daily_exposure:dailyExposure,game_exposure:games,
    daily_cap:balance>0&&data.daily_cap_pct!==null?balance*data.daily_cap_pct/100:null,
    daily_exposure_pct:balance>0?100*dailyExposure/balance:null};
}
