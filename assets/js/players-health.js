const windows = ['season','last10','last5'];
const situations = ['general','5v5','5v4','4v5'];
const finite = v => typeof v === 'number' && Number.isFinite(v);
const close = (a,b) => finite(a) && finite(b) && Math.abs(a-b)<1e-6;

export function inspectPlayerPair(pair, game, now=Date.now()) {
  if (!pair || pair.status !== 'pregame_snapshot') return 'Sin captura prepartido de rendimiento';
  const start=Date.parse(game.startTimeUTC), captured=Date.parse(pair.observed_at);
  if (pair.game_id!==String(game.id) || pair.start_time_utc!==game.startTimeUTC ||
      !Number.isFinite(captured) || captured>=start || captured>now+5000 || pair.cutoff_exclusive!==true) return 'Corte prepartido no válido';
  const cutoff = new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(start));
  if (pair.cutoff_date!==cutoff) return 'Fecha de corte no válida';
  const live=['LIVE','CRIT','FINAL','OFF'].includes(game.gameState);
  if (now<start && !live && now-captured>26*3600000) return 'Rendimiento pendiente de actualización';
  return null;
}

export function inspectPlayers(data, schedule, now=Date.now()) {
  if (!data || data.mode!=='production' || data.schema_version!==1 || data.calculation_version!==2 ||
      data.official_coverage_policy!=='per_player_team_reference_v1' || data.time_unit!=='seconds') return 'Formato individual pendiente de validar';
  if (data.date!==schedule.date) return 'Rendimiento de otra jornada';
  let partial=0, usage=0;
  for(const game of schedule.games) {
    const pair=data.games?.[String(game.id)];
    const problem=inspectPlayerPair(pair,game,now); if(problem)return problem;
    if(pair.refresh_error)return 'Se conserva una captura anterior; falló la renovación';
    const audit=Object.values(pair.source_audit || data.sources || {});
    if(!audit.length || audit.some(s=>s.nhl_summary?.scope!=='per_player_with_team_reference' ||
       s.nhl_summary?.pagination_verified!==true || s.nhl_summary?.team_reference_verified!==true ||
       s.nhl_timeonice?.pagination_verified!==true || s.moneypuck_skaters?.read_to_end!==true || s.moneypuck_lines?.read_to_end!==true)) return 'Cobertura de fuentes sin contrastar';
    for(const side of ['away','home']) {
      const team=pair[side];
      if(team?.team_id!==game[`${side}Team`].id || !Object.keys(team.players || {}).length)return 'Falta la plantilla individual';
      for(const [pid, player] of Object.entries(team.players)) {
        if(player.player_id!==pid)return 'Identidad individual no válida';
        for(const window of windows) {
          const period=player.periods?.[window], n=period?.sample_appearances;
          if(!Number.isInteger(n) || n<0 || (window==='last5' && n>5) || (window==='last10' && n>10))return 'Muestra individual no válida';
          const reference=period.situations?.general?.expected_game_ids;
          for(const situation of situations) {
            const p=period.situations?.[situation], ids=p?.expected_game_ids;
            if(!p || p.situation!==situation || p.sample_appearances!==n || !Array.isArray(ids) || ids.length!==n ||
               new Set(ids).size!==n || ids.includes(String(game.id)) || JSON.stringify(ids)!==JSON.stringify(reference) ||
               JSON.stringify(p.game_ids)!==JSON.stringify(ids))return 'Apariciones o situaciones incompatibles';
            if(!n) { if(p.status!=='no_sample' || Object.values(p.totals).some(v=>v!==null))return 'Sin muestra convertido en cero'; continue; }
            for(const [key,value] of Object.entries(p.totals || {})) {
              const count=p.available_games_by_field?.[key];
              if(!Number.isInteger(count) || count<0 || count>n || (count<n && value!==null) || (count===n && (!finite(value) || value<0)))return 'Valor incompleto presentado como válido';
            }
            const complete=Object.values(p.available_games_by_field || {}).every(count=>count===n);
            if(p.coverage_verified!==complete)return 'Estado de cobertura incompatible';
            if(p.totals.seconds!==null && !close(p.sample_minutes,p.totals.seconds/60))return 'Minutos incompatibles';
            if(p.totals.seconds===null && p.sample_minutes!==null)return 'Minutos sin cobertura';
            for(const key of ['goals','assists','points','shots','attempts']) {
              const expected=p.totals[key]===null ? null : p.totals[key]/n;
              if(expected===null ? p.metrics[key+'_per_appearance']!==null : !close(p.metrics[key+'_per_appearance'],expected))return 'Promedio individual incompatible';
            }
            for(const [key,field] of [['sog_per60','shots'],['attempts_per60','attempts'],['ixg_per60','ixg']]) {
              const denominator=p.totals.seconds, numerator=p.totals[field];
              const expected=finite(numerator) && finite(denominator) && denominator>0 ? numerator/denominator*3600 : null;
              if(expected===null ? p.metrics[key]!==null : !close(p.metrics[key],expected))return 'Tasa por minuto incompatible';
            }
            for(const prefix of ['on','off']) {
              const a=p.totals[prefix+'_xgf'], b=p.totals[prefix+'_xga'];
              const expected=finite(a) && finite(b) && a+b>0 ? a/(a+b)*100 : null;
              if(expected===null ? p.metrics[prefix+'_xgf_pct']!==null : !close(p.metrics[prefix+'_xgf_pct'],expected))return 'Porcentaje on/off incompatible';
            }
            if(p.coverage_verified!==true)partial++;
          }
          if(n && !period.usage_coverage_verified)usage++;
          for(const rates of Object.values(period.frequencies || {}))for(const f of rates) {
            if(f.sample!==n || f.modeled_probability!==null)return 'Frecuencia o definición incompatible';
            if(f.coverage_verified) {
              if(!n || f.available_sample!==n || !Number.isInteger(f.over_count) || f.over_count<0 || f.over_count>n || !close(f.historical_frequency,f.over_count/n))return 'Frecuencia histórica incompatible';
            } else if(f.historical_frequency!==null || f.over_count!==null)return 'Frecuencia parcial sin advertencia';
          }
        }
        if((player.recent_games || []).some(r=>r.game_id===String(game.id) || r.date>=pair.cutoff_date))return 'Histórico posterior al corte';
      }
      for(const unitPeriod of Object.values(team.historical_units || {})) {
        if(unitPeriod.situation!=='5v5' || unitPeriod.team_game_ids?.includes(String(game.id)))return 'Corte de líneas históricas no válido';
        for(const unit of unitPeriod.units || [])if(typeof unit.line_id!=='string' || unit.observed_game_ids.some(id=>!unitPeriod.team_game_ids.includes(id)))return 'Identidad o muestra de línea no válida';
      }
    }
  }
  if(partial || usage)return `Cobertura parcial: ${partial} ventanas por situación y ${usage} ventanas de uso; valores incompletos con —`;
  if(data.source_issues?.length)return 'Fuentes con incidencias; revisar detalle individual';
  return null;
}
