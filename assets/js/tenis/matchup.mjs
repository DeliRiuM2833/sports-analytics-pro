// Cruce de estilos y cara a cara de tenis (fase 3).
// Cruce de estilos: se calcula en la página desde los agregados de
// temporada de performance.json (fase 2) —qué arma de cada jugador
// choca contra qué debilidad del otro—, como el matchup táctico de
// NBA/NHL. Cara a cara: data/tenis/matchup.json, agregados derivados
// del archivo de Jeff Sackmann (CC BY-NC-SA 4.0, atribución visible)
// más lo reciente de TennisMyLife. El cruce con la jornada de ESPN es
// por nombre normalizado con respaldo por tokens único; sin cruce se
// declara «sin datos guardados», nunca se inventa un historial.
import {
  decimal1, normalizeName, pct, recordLabel, surfaceName, winShare,
} from './performance.mjs?v=8cd0bdfadb40';

export function pairKey(keyA, keyB) {
  return [keyA, keyB].sort().join('|');
}

// Clave guardada de un jugador de la jornada, o null sin cruce único.
export function resolveKey(players, espnName) {
  if (!players || !espnName) return null;
  const key = normalizeName(espnName);
  if (players[key]) return key;
  const tokens = key.split(' ').sort().join(' ');
  const matches = Object.keys(players)
    .filter((k) => k.split(' ').sort().join(' ') === tokens);
  return matches.length === 1 ? matches[0] : null;
}

// {status:'ok', ...serie orientada a aName/bName} |
// {status:'never'} ambos conocidos sin cruces guardados |
// {status:'unknown', missing:[nombres]} sin cruce de nombre.
export function findHeadToHead(block, aName, bName) {
  if (!block) return { status: 'unknown', missing: [aName, bName] };
  const keyA = resolveKey(block.players, aName);
  const keyB = resolveKey(block.players, bName);
  const missing = [keyA ? null : aName, keyB ? null : bName].filter(Boolean);
  if (missing.length) return { status: 'unknown', missing };
  const pair = block.pairs?.[pairKey(keyA, keyB)];
  if (!pair) return { status: 'never' };
  const flip = pairKey(keyA, keyB).split('|')[0] !== keyA;
  const orient = (record) => (flip ? [record[1], record[0]] : [...record]);
  return {
    status: 'ok',
    wins: orient(pair.w),
    surfaces: Object.fromEntries(
      Object.entries(pair.s || {}).map(([s, rec]) => [s, orient(rec)])),
    last: (pair.last || []).map((m) => ({
      ...m,
      winner: (flip ? 1 - m.w : m.w) === 0 ? aName : bName,
    })),
  };
}

const srv = (p, field) => p?.srv?.season?.[field] ?? null;
const ret = (p, field) => p?.ret?.season?.[field] ?? null;
const vsShare = (p, field) => winShare(p?.vs?.[field]);

function damageBullets(p, rival, name, rivalName) {
  const bullets = [];
  if (ret(p, 'r2') != null && srv(rival, 'sw') != null) {
    bullets.push({
      title: 'Resto contra el segundo saque',
      text: `gana ${pct(ret(p, 'r2'))} contra el segundo saque rival y `
        + `${rivalName} protege el suyo al ${pct(srv(rival, 'sw'))}`
        + (srv(rival, 'fp') != null
          ? `; si ${rivalName} baja de su ${pct(srv(rival, 'fp'))} de `
            + 'primeros, entra a cada juego de resto'
          : ''),
    });
  }
  if (srv(p, 'ace') != null && srv(p, 'fw') != null
      && srv(p, 'hold') != null) {
    bullets.push({
      title: 'Saque gratis',
      text: `${decimal1(srv(p, 'ace'))} ases por partido, `
        + `${pct(srv(p, 'fw'))} con el primer saque y `
        + `${pct(srv(p, 'hold'))} de juegos de saque ganados; si `
        + `sostiene ese nivel, ${rivalName} casi no ve break points`,
    });
  }
  if (ret(p, 'r1') != null && srv(rival, 'fp') != null) {
    bullets.push({
      title: `Presión sobre el saque de ${rivalName}`,
      text: `${rivalName} mete ${pct(srv(rival, 'fp'))} de primeros`
        + (srv(rival, 'df') != null
          ? ` y hace ${decimal1(srv(rival, 'df'))} dobles faltas`
          : '')
        + `; ${name} gana ${pct(ret(p, 'r1'))} contra el primer saque `
        + 'rival y castiga el segundo con el resto adelantado',
    });
  }
  if (ret(p, 'bpc') != null && vsShare(p, 'decisivo') != null) {
    bullets.push({
      title: 'Peloteo largo y físico',
      text: `convierte ${pct(ret(p, 'bpc'))} de break points y gana `
        + `${pct(vsShare(p, 'decisivo'))} de sets decisivos `
        + `(${recordLabel(p.vs.decisivo)}); alargar los puntos le quita `
        + `a ${rivalName} el tiro corto de saque`,
    });
  }
  if (vsShare(p, 'tb') != null && vsShare(p, 'remonta') != null) {
    bullets.push({
      title: 'Set parejo y cierre',
      text: `gana ${pct(vsShare(p, 'tb'))} de tiebreaks `
        + `(${recordLabel(p.vs.tb)}) y remonta `
        + `${pct(vsShare(p, 'remonta'))} tras perder el primer set; `
        + 'el set que se aprieta le favorece',
    });
  }
  if (vsShare(p, 'cierra') != null) {
    bullets.push({
      title: 'Ventaja temprana',
      text: `tras ganar el primer set cierra `
        + `${pct(vsShare(p, 'cierra'))} de las veces `
        + `(${recordLabel(p.vs.cierra)}); su daño es ponerse arriba `
        + 'y no soltar',
    });
  }
  return bullets.slice(0, 3);
}

function crossRow(label, weapon, weakness, reading) {
  return { label, weapon, weakness, reading };
}

// Tabla arma vs debilidad + tarjetas «dónde puede dañar cada uno».
// Sin agregados de uno de los dos devuelve null: no se inventa.
export function styleCross(pa, pb, aName, bName) {
  if (!pa?.srv?.season || !pb?.srv?.season
      || !pa?.ret?.season || !pb?.ret?.season) return null;
  const rows = [
    crossRow(`Resto de ${aName} vs 2do saque de ${bName}`,
      `${pct(ret(pa, 'r2'))} contra 2do saque · `
      + `${pct(ret(pa, 'bpc'))} BP convertidos`,
      `${bName} protege su 2do al ${pct(srv(pb, 'sw'))}`,
      ret(pa, 'r2') > 1 - srv(pb, 'sw')
        ? `la grieta principal de ${bName}`
        : `${bName} protege bien su segundo saque`),
    crossRow(`Saque de ${bName} vs resto de ${aName}`,
      `${decimal1(srv(pb, 'ace'))} ases · ${pct(srv(pb, 'fw'))} con `
      + `1er saque · ${pct(srv(pb, 'hold'))} juegos de saque`,
      `${aName} gana ${pct(ret(pa, 'r1'))} contra 1er saque rival`,
      srv(pb, 'fw') >= 0.72
        ? `si entra el primero, manda ${bName}`
        : `el primer saque de ${bName} no cierra el punto solo`),
    crossRow(`Resto de ${bName} vs 2do saque de ${aName}`,
      `${pct(ret(pb, 'r1'))} contra 1er saque · `
      + `${pct(ret(pb, 'r2'))} contra 2do`,
      `${aName}: ${pct(srv(pa, 'fp'))} primeros, `
      + `${decimal1(srv(pa, 'df'))} dobles faltas`,
      srv(pa, 'fp') < 0.62
        ? `${aName} necesita subir el % de primeros`
        : `${aName} esconde su segundo saque metiendo primeros`),
    crossRow(`Saque de ${aName} vs resto de ${bName}`,
      `${decimal1(srv(pa, 'ace'))} ases · ${pct(srv(pa, 'fw'))} con `
      + `1er saque · ${pct(srv(pa, 'hold'))} juegos de saque`,
      `${bName} gana ${pct(ret(pb, 'r1'))} contra 1er saque rival`,
      srv(pa, 'fw') >= 0.72
        ? `si entra el primero, manda ${aName}`
        : `el primer saque de ${aName} no cierra el punto solo`),
    crossRow('Presión en break points',
      `${aName} convierte ${pct(ret(pa, 'bpc'))} · ${bName} salva `
      + `${pct(srv(pb, 'bps'))}`,
      `${bName} convierte ${pct(ret(pb, 'bpc'))} · ${aName} salva `
      + `${pct(srv(pa, 'bps'))}`,
      'el BP es el punto que decide sets'),
    crossRow('Set parejo / tiebreak',
      `${aName} gana ${pct(vsShare(pa, 'tb'))} de tiebreaks `
      + `(${recordLabel(pa.vs?.tb)})`,
      `${bName} gana ${pct(vsShare(pb, 'tb'))} `
      + `(${recordLabel(pb.vs?.tb)})`,
      Math.abs(vsShare(pa, 'tb') - vsShare(pb, 'tb')) <= 0.05
        ? 'tiebreak parejo'
        : `leve ${vsShare(pa, 'tb') > vsShare(pb, 'tb') ? aName : bName} `
          + 'en el set apretado'),
  ];
  return {
    damageA: damageBullets(pa, pb, aName, bName),
    damageB: damageBullets(pb, pa, bName, aName),
    rows,
  };
}

// «Cómo leerlo · cruce de estilos»: los dos choques principales y el
// cara a cara como contexto, sin que mande con pocos partidos en la
// superficie del partido.
export function styleReading(pa, pb, aName, bName, h2h, surface = null) {
  if (!pa || !pb) return null;
  const parts = [
    `El partido se decide en dos choques: el resto de ${aName} contra `
    + `el segundo saque de ${bName} (${pct(ret(pa, 'r2'))} contra `
    + `${pct(srv(pb, 'sw'))} de protección), y el saque de ${bName} `
    + `(${pct(srv(pb, 'fw'))} con el primero) contra un ${aName} que `
    + 'necesita peloteo largo para dañar. Del otro lado, '
    + `${bName} castiga el segundo saque de ${aName} al `
    + `${pct(ret(pb, 'r2'))}.`,
  ];
  if (h2h?.status === 'ok') {
    const [wa, wb] = h2h.wins;
    const leader = wa === wb ? null : (wa > wb ? aName : bName);
    let text = `El cara a cara suma contexto —serie ${wa}-${wb}`
      + (leader ? ` para ${leader}` : ' empatada');
    const surfaceRec = surface ? h2h.surfaces[surface] : null;
    if (surfaceRec) {
      text += `, ${surfaceRec[0]}-${surfaceRec[1]} en `
        + surfaceName(surface).toLowerCase();
    }
    if (h2h.last.length) {
      text += ` y el último cruce lo ganó ${h2h.last[0].winner}`;
    }
    text += '—';
    const surfaceMatches = surfaceRec
      ? surfaceRec[0] + surfaceRec[1] : 0;
    if (!surface || surfaceMatches < 6) {
      text += ', aunque con pocos partidos'
        + (surface ? ' en esta superficie' : '')
        + ' no manda sobre el cruce de estilos: confirma que ninguno '
        + 'domina al otro y que el primer quiebre pesa más que el '
        + 'historial.';
    } else {
      text += `, con ${surfaceMatches} partidos en `
        + `${surfaceName(surface).toLowerCase()} ya es una muestra que `
        + 'pesa junto al cruce de estilos.';
    }
    parts.push(text);
  } else if (h2h?.status === 'never') {
    parts.push('Sin cruces guardados entre ambos: el cara a cara no '
      + 'suma contexto y manda el cruce de estilos.');
  }
  return parts.join(' ');
}
