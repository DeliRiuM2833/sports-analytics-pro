import { loadPlayerStatistics, renderPlayerStatistics, injuryImpact } from './player-statistics.js?v=independent-load-v1';
import { inspectLineups } from './lineups-health.js?v=lineups-v1';

const zone = 'America/Caracas';
const status = {projected:'Proyectada',confirmed:'Confirmada',disputed:'Por verificar',pending:'Pendiente',partial:'Parcial'};
const availability = {unavailable:'Baja publicada',doubtful:'En duda',scratched:'Descarte deportivo',disputed:'Por verificar',unknown:'Estado sin precisar'};
const groupNames = {f1:'Línea 1',f2:'Línea 2',f3:'Línea 3',f4:'Línea 4',d1:'Pareja 1',d2:'Pareja 2',d3:'Pareja 3',pp1:'PP1',pp2:'PP2',pk1:'PK1',pk2:'PK2'};

function node(tag, cls = '', text) {
  const element = document.createElement(tag);
  if (cls) element.className = cls;
  if (text !== undefined) element.textContent = String(text);
  return element;
}
function label(value) { return typeof value === 'string' ? value : value?.default || ''; }
function date(value) {
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? new Intl.DateTimeFormat('es-VE',{timeZone:zone,dateStyle:'short',timeStyle:'short'}).format(timestamp) : 'No publicada';
}
function details(title, open = false) {
  const box = node('details','lp-details'); box.open = open;
  box.append(node('summary','',title)); const body = node('div','lp-detail-body'); box.append(body);
  return {box,body};
}
function link(title, value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:') return node('span','',title);
    const a = node('a','',title); a.href = url.href; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
  } catch { return node('span','',title); }
}
function picture(player) {
  const avatar = node('span','lp-avatar');
  const initials = String(player.name || '').split(/\s+/).slice(0,2).map(s => s[0] || '').join('');
  avatar.append(node('span','',initials));
  try {
    const url = new URL(player.headshot);
    if (url.protocol === 'https:' && url.hostname === 'assets.nhle.com') {
      const img = node('img'); img.src = url.href; img.alt = ''; img.loading = 'lazy';
      img.addEventListener('error', () => img.remove(), {once:true}); avatar.append(img);
    }
  } catch {}
  return avatar;
}

export async function enhanceLineups(schedule, game, container) {
  const root = node('article'); root.id = 'sap-players'; root.setAttribute('aria-busy','true');
  root.append(node('p','lp-eyebrow','SPORTS ANALYTICS PRO · NHL'),node('h2','','Alineaciones, bajas y análisis individual de jugadores'));
  const body = node('div','lp-content','Cargando alineaciones y bajas…'); root.append(body); container.append(root);
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    let data;
    try {
      const response = await fetch('data/nhl/lineups.json?game_id='+encodeURIComponent(String(game.id)),{cache:'no-store',signal:controller.signal});
      if (!response.ok) throw new Error('Alineaciones y bajas no disponibles (HTTP '+response.status+').');
      data = await response.json();
    } catch (error) {
      if (controller.signal.aborted) throw new Error('El archivo de alineaciones no respondió a tiempo.');
      throw error;
    } finally {
      clearTimeout(timer);
    }
    const pair = data.games?.[String(game.id)];
    if (data.schema_version !== 1 || data.mode !== 'production' || data.date !== schedule.date ||
        !pair || pair.game_id !== String(game.id) || pair.start_time_utc !== game.startTimeUTC) {
      throw new Error('No hay datos de alineaciones que correspondan a este encuentro.');
    }
    if (pair.status === 'no_pregame_snapshot') throw new Error('Sin captura prepartido. No se reconstruye la alineación después del inicio.');
    const captured = Date.parse(pair.observed_at), start = Date.parse(game.startTimeUTC);
    if (!Number.isFinite(captured) || captured >= start || captured > Date.now() + 5000) throw new Error('Captura fuera del corte prepartido.');
    let statistics = {error:'Cargando rendimiento individual…'};
    let requestedStatistics = false;

    function requestStatistics() {
      if (requestedStatistics) return;
      requestedStatistics = true;
      void loadPlayerStatistics(schedule,game).then(value => {
        statistics = value;
        if (tab !== 'lines') render();
      }).catch(() => {
        statistics = {error:'Rendimiento individual no disponible.'};
        if (tab !== 'lines') render();
      });
    }
    const statisticsState={window:'last5',situation:'general',market:'shots'};
    let side = 'away', tab = 'lines', selected = null;
    const regionId = `lp-view-${game.id}`;

    function person(entry, team) {
      const player = team.players?.[entry.player_id] || {name:entry.name};
      const button = node('button','lp-person'); button.type = 'button';
      button.dataset.playerId = entry.player_id || '';
      button.setAttribute('aria-label',`Ver a ${player.name}`);
      button.append(picture(player),node('span','lp-player-name',player.name));
      if (player.number !== undefined && player.number !== null) button.append(node('small','lp-sub',`#${player.number} · ${player.position || '—'}`));
      if (!entry.player_id) button.append(node('small','lp-warning','Identidad por verificar'));
      button.addEventListener('click', () => {selected = entry; tab='stats'; render(); root.querySelector('.lp-selected')?.scrollIntoView({block:'nearest'});});
      return button;
    }

    function unit(group, team) {
      const box = node('section','lp-unit'); box.dataset.group = group.group;
      const header = node('div','lp-unit-head');
      header.append(node('h4','',groupNames[group.group] || group.group),node('span',`lp-badge ${group.status === 'disputed' ? 'lp-warn' : ''}`,status[group.status] || 'Pendiente'));
      box.append(header);
      const people = node('div',`lp-people ${group.group.startsWith('d') ? 'lp-pair' : group.group.startsWith('p') ? 'lp-special' : ''}`);
      for (const player of group.players || []) people.append(person(player,team));
      if (!group.players?.length) people.append(node('p','lp-sub','Sin unidad publicada.'));
      box.append(people);
      box.append(node('p','lp-sub',group.support_count >= 2 ? `Coinciden ${group.support_count} de 3 fuentes en estos integrantes.` : 'Una fuente o identidad pendiente de contrastar.'));
      const versions = details('Ver versiones y fuentes');
      for (const version of group.versions || []) {
        const row = node('div','lp-evidence');
        row.append(node('strong','',version.provider),node('p','',version.players.map(p => p.name).join(' · ')),
          node('p','lp-sub',`${version.can_compare ? 'Identidades contrastables' : 'Identidad o unidad incompleta'} · Consulta: ${date(version.checked_at)}`));
        versions.body.append(row);
      }
      versions.body.append(node('p','lp-sub','Coincidir en una proyección no confirma la alineación del partido. ESPN puede aportar lesiones sin publicar líneas.'));
      box.append(versions.box); return box;
    }

    function selection(team) {
      if (!selected) return null;
      const box = node('section','lp-selected');
      const player = team.players?.[selected.player_id] || {name:selected.name};
      const header = node('div','lp-unit-head'); header.append(node('h3','',player.name));
      const close = node('button','lp-close','Cerrar ficha'); close.type = 'button'; close.addEventListener('click',()=>{selected=null;tab='lines';render();});header.append(close);box.append(header);
      const roles = [...(team.groups || []),...(team.special_units || [])].filter(g => g.players.some(p => p.player_id && p.player_id === selected.player_id));
      box.append(node('p','',roles.length ? roles.map(g => `${groupNames[g.group]} · ${status[g.status] || 'Pendiente'}`).join(' / ') : 'Sin rol publicado con identidad resuelta.'));
      const injury = team.injuries?.find(p => p.player_id && p.player_id === selected.player_id);
      box.append(node('p','lp-note',injury ? `Disponibilidad: ${availability[injury.status] || 'Por verificar'}.` : 'Sin aviso de baja identificado en las fuentes consultadas; esto no confirma disponibilidad.'));
      if(statistics.error)box.append(node('p','lp-sub',statistics.error));
      return box;
    }

    function render() {
      if (tab !== 'lines') requestStatistics();
      const team = pair[side]; body.replaceChildren();
      if (!team?.players || !Array.isArray(team.groups)) { body.append(node('p','lp-warning','No hay una plantilla y alineación completas para este equipo.')); return; }
      const matchup = node('div','lp-matchup');
      for (const key of ['away','home']) {
        const t = game[`${key}Team`], box = node('div','lp-team');
        try {
          const url = new URL(t.logo);
          if (url.protocol === 'https:' && url.hostname === 'assets.nhle.com') {
            const img = node('img');img.src=url.href;img.alt='';img.width=50;img.height=50;img.addEventListener('error',()=>img.remove(),{once:true});box.append(img);
          }
        } catch {}
        box.append(node('h3','',label(t.commonName) || t.abbrev),node('span','lp-badge',status[pair[key]?.lineup_status] || 'Pendiente'));matchup.append(box);
      }
      body.append(matchup);
      const switcher = node('div','lp-controls'); switcher.setAttribute('aria-label','Equipo que consultas');
      for (const key of ['away','home']) {
        const button = node('button','',game[`${key}Team`].abbrev);button.type='button';button.dataset.side=key;button.setAttribute('aria-pressed',String(side===key));
        button.addEventListener('click',()=>{side=key;selected=null;render();});switcher.append(button);
      }
      body.append(switcher);
      const nav = node('div','lp-controls');nav.setAttribute('role','tablist');nav.setAttribute('aria-label','Alineaciones y bajas');
      for (const [key,title] of [['lines','Alineaciones'],['injuries','Bajas y ausencias'],['stats','Estadísticas'],['shots','Tiros'],['matchup','Matchup individual'],['form','Forma'],['props','Props']]) {
        const b=node('button','',title);b.type='button';b.id=`lp-tab-${key}-${game.id}`;b.dataset.tab=key;b.setAttribute('role','tab');b.setAttribute('aria-controls',regionId);b.setAttribute('aria-selected',String(tab===key));
        b.addEventListener('click',()=>{tab=key;render();});nav.append(b);
      }
      body.append(nav);
      if (Date.now() >= start || pair.frozen) body.append(node('p','lp-note','Captura congelada previa al inicio.'));
      else if (Date.now()-captured>45*60000) body.append(node('p','lp-warning','Más de 45 minutos sin renovar esta captura. Revisa la vigencia.'));
      if (team.lineup_status==='disputed') body.append(node('p','lp-warning','Las fuentes discrepan. Revisa las versiones antes de considerar confirmada una línea.'));
      const selectedBox=selection(team);if(selectedBox)body.append(selectedBox);
      const region=node('div','lp-view');region.id=regionId;region.setAttribute('role','tabpanel');region.setAttribute('aria-labelledby',`lp-tab-${tab}-${game.id}`);region.setAttribute('aria-live','polite');
      if (tab==='lines') {
        region.append(node('h3','lp-heading','Líneas ofensivas'));
        for(const group of team.groups.filter(g=>g.group.startsWith('f')))region.append(unit(group,team));
        region.append(node('h3','lp-heading','Parejas defensivas'));
        for(const group of team.groups.filter(g=>g.group.startsWith('d')))region.append(unit(group,team));
        for(const [prefix,title] of [['pp','Power Play · PP1 / PP2'],['pk','Penalty Kill · PK1 / PK2']]) {
          const section=details(title);section.box.dataset.units=prefix;
          for(const group of team.special_units.filter(g=>g.group.startsWith(prefix)))section.body.append(unit(group,team));region.append(section.box);
        }
      } else if(tab==='injuries') {
        region.append(node('p','lp-note','Bajas médicas y descartes deportivos se muestran por separado. Las ausencias en una fuente no se interpretan como altas.'));
        for(const injury of team.injuries) {
          const box=node('section','lp-injury');box.dataset.injuryId=injury.player_id || '';
          const header=node('div','lp-unit-head');header.append(node('h3','',team.players[injury.player_id]?.name || injury.name),node('span',`lp-badge ${injury.status==='disputed'?'lp-warn':''}`,availability[injury.status]||'Sin información'));box.append(header);
          box.append(node('p','lp-sub',injury.verification==='corroborated'?`Coincidencia entre ${injury.source_count} fuentes.`:injury.status==='disputed'?'Hay información incompatible entre fuentes o con las proyecciones.':'Fuente única o identidad pendiente de resolver.'));
          const evidence=details('Ver estado por fuente');
          for(const source of injury.evidence) {
            const row=node('div','lp-evidence');row.append(node('strong','',`${source.provider} · ${source.raw_status || 'Sin estado publicado'}`),
              node('p','lp-sub',`Publicado: ${date(source.reported_at)} · Consulta: ${date(source.checked_at)}`),link('Abrir fuente',source.origin_url || source.url));evidence.body.append(row);
          }
          box.append(injuryImpact(statistics.pair?.[side]?.players?.[injury.player_id]),evidence.box);region.append(box);
        }
        if(!team.injuries.length)region.append(node('p','lp-note','Sin bajas publicadas en las fuentes consultadas. Esto no confirma disponibilidad.'));
      }
      if(!['lines','injuries'].includes(tab))renderPlayerStatistics({region,loaded:statistics,side,tab,selected,state:statisticsState,lineupTeam:team,rerender:render,onSelect:pid=>{selected={player_id:pid,name:statistics.pair[side].players[pid].name};render();}});
      body.append(region);
      const sources=details('Fuentes, muestra y actualización');sources.box.dataset.sources='true';
      for(const source of team.sources) {
        const row=node('div','lp-evidence');row.append(node('strong','',source.provider),node('p','',source.status==='observed'?'Fuente consultada':'Fuente no disponible o pendiente de validar'),
          node('p','lp-sub',`Consulta: ${date(source.checked_at)} · Publicación: ${date(source.reported_at)}`));
        if(source.provider==='ESPN')row.append(node('p','lp-sub','Lesiones consultadas; sin líneas anunciadas en el formato verificado.'));
        if(source.provider==='Daily Faceoff')row.append(node('p','lp-sub','Líneas y roles especiales publicados. Las noticias antiguas de la ficha no confirman este partido.'));
        row.append(link('Abrir publicación',source.origin_url || source.url));sources.body.append(row);
      }
      const unknown=[...new Set(team.sources.flatMap(s=>Object.values(s.groups || {}).flat().filter(p=>p.identity_status!=='matched').map(p=>p.name)))];
      if(unknown.length)sources.body.append(node('p','lp-warning',`Identidad por verificar: ${unknown.join(', ')}.`));
      const health=inspectLineups(data,{...schedule,games:[game]});if(health)sources.body.append(node('p','lp-warning',health));
      body.append(sources.box,node('p','lp-updated',`Alineaciones y bajas actualizadas: ${date(pair.observed_at)} · Caracas · Consulta prevista cada 15 minutos. Rendimiento individual: actualización diaria y reintentos de cobertura; captura propia indicada en su ficha.`));
    }
    render();
  } catch(error) {body.replaceChildren(node('p','lp-warning',error.message));}
  finally {root.setAttribute('aria-busy','false');}
}
