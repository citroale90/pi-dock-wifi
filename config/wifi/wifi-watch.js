(() => {
  'use strict';
  const root = document.getElementById('wifiWatch');
  const it = document.documentElement.lang !== 'en';
  const t = (a,b) => it ? a : b;
  const endpoint = '/cgi-bin/wifi.sh';
  const labels = {
    HEALTHY:t('Regolare','Healthy'), SUSPECT:t('Sospetta','Suspect'),
    AUTHENTICATING:t('Autenticazione','Authenticating'),
    authenticating:t('Recupero sospeso durante l’autenticazione','Recovery paused during authentication'),
    DEGRADED:t('Degradata','Degraded'), BLOCKED:t('Blocco confermato','Confirmed stall'),
    UNKNOWN:t('Dati insufficienti','Insufficient data'), FAILED:t('Recupero fallito','Recovery failed'),
    RECOVERING:t('Recupero in corso','Recovering'), COOLDOWN:t('In attesa','Cooldown'),
    responses:t('Risposte locali ricevute','Local replies received'),
    mixed:t('Altri client rispondono','Other clients reply'),
    reference:t('Riferimento non raggiungibile','Reference unreachable'),
    arp_pattern:t('Richieste ARP ripetute con risposta del gateway','Repeated ARP with gateway replies'),
    unproven:t('Nessuna risposta verificata','No verified reply'),
    insufficient:t('Indizi isolati','Isolated evidence'), no_targets:t('Nessun client verificabile','No testable client'),
    control:t('Controllo AP assente','AP control missing'), probe:t('Sonda non disponibile','Probe unavailable'),
    bridge:t('Bridge non operativo','Bridge down'), inactive:t('Radio disattivata o in attesa','Disabled or waiting'),
    inventory:t('Associazioni incomplete','Incomplete associations'),link:t('Collegamento inattivo','Link down'),
    startup:t('Stabilizzazione','Stabilising'), maintenance:t('Manutenzione','Maintenance'),
    changed:t('Configurazione cambiata','Configuration changed'), shared:t('Possibile guasto comune','Possible shared fault'),
    hourly:t('Limite orario','Hourly limit'), cooldown:t('Pausa di sicurezza','Cooldown'), wps:'WPS',
    clock:t('Verifica orologio','Check clock'), busy:t('Operazione in corso','Busy'),
    observe:t('Solo monitoraggio','Monitor only'), auto:t('Recupero automatico','Automatic recovery'),
    off:t('Disattivato','Off'), manual:t('Manuale','Manual'), interrupted:t('Interrotto','Interrupted'),
    pending:t('In corso','In progress'), restored:t('Ripristino verificato','Verified recovery'),
    reenable:t('Nuovo tentativo di sola riattivazione','Retrying enable only'),
    enable_failed:t('Riattivazione fallita','Enable failed'), disable_failed:t('Disattivazione fallita','Disable failed'),
    unverified:t('Ripristino non verificato','Recovery unverified'), rejected:t('Operazione rifiutata','Request rejected'),
    timeout:'Timeout', checked:t('Controllo terminato','Check complete'), responding:t('Il client risponde','Client responded'),
    unavailable:t('Non disponibile','Unavailable'), command:t('Errore di controllo','Control error')
  };
  const msg = code => labels[code] || code || '—';
  const fmt = value => value ? new Date(value*1000).toLocaleString(it?'it-IT':'en-GB',
    {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'}) : '—';
  const el = (type,text,css) => {
    const n=document.createElement(type);
    if(text!=null)n.textContent=text;
    if(css)n.className=css;
    return n;
  };
  const button = (text,handler) => {
    const b=el('button',text,'btn-sm');
    b.type='button'; b.onclick=handler;
    return b;
  };
  const bar=el('div',null,'ww-bar'), grid=el('div',null,'ww-grid');
  const status=el('span'), info=el('p',null,'ww-message');
  const dialog=el('dialog'), title=el('h3');
  const settings=button(t('Impostazioni','Settings'),configure);
  const proxies=button(t('Ripetitori','Repeaters'),configureProxies);
  const close=button(t('Annulla','Cancel'),()=>dialog.close());
  const notice=el('p',null,'ww-message');
  info.setAttribute('role','status');
  notice.setAttribute('role','alert');
  title.id='ww-title';
  dialog.setAttribute('aria-labelledby',title.id);
  bar.append(el('strong','Watchdog Wi-Fi'),status,settings,proxies);
  const history=window.wifiDetails?.historyPanel?.(t('Storico interventi','Recovery history'),
    [t('Data e ora','Date and time'),t('Esito','Outcome'),'Radio',t('Dettagli','Details')],
    t('Nessun intervento registrato','No interventions recorded'));
  root.append(bar,grid,info,dialog);
  if(history)info.after(history.panel);
  let snapshot,waiting,loading=false;
  async function send(data) {
    notice.textContent='';
    try {
      const r=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json',
        'X-Dashboard-Request':'1'},body:JSON.stringify(data),signal:AbortSignal.timeout(6000)});
      if(!r.ok)throw Error();
      const reply=await r.json();
      waiting=reply.id;
      info.textContent=waiting?t('Richiesta in coda','Request queued'):t('Impostazioni salvate','Settings saved');
      dialog.close();
      setTimeout(load,1250);
    } catch {
      const out=dialog.open?notice:info;
      out.textContent=t('Richiesta non confermata. Verifica stato e impostazioni prima di riprovare.',
                        'Request not confirmed. Check status and settings before retrying.');
    }
  }
  function configureProxies(){
    const previous=snapshot.config.repeaters||{},previous_api=snapshot.repeater_api||{};
    const form=el('form'),input=el('textarea'),footer=el('div',null,'ww-actions');
    const label=el('label',t('Una riga per ripetitore · MAC [IPv4] [percorso API]','One repeater per line · MAC [IPv4] [API path]'));
    input.rows=5;input.spellcheck=false;input.autocapitalize='none';
    input.value=Object.entries(previous).map(([m,ip])=>[m,ip,previous_api[m]].filter(Boolean).join(' ')).join('\n');
    input.placeholder='02:00:00:00:00:01 /clients';
    label.append(input);
    footer.append(close,el('button',t('Salva','Save'),'btn-sm ww-primary'));
    title.textContent=t('Ripetitori Proxy ARP','Proxy ARP repeaters');
    notice.textContent='';
    form.append(el('p',t('Senza IPv4 viene usato il lease DHCP. Aggiungi un percorso per leggere la lista JSON dal ripetitore ogni 15 secondi.',
      'Omit IPv4 to use DHCP. Add a path to read the repeater’s JSON list every 15 seconds.')),
      label,el('p',t('Esempi di percorso · /clients oppure :8080/api/stations. Solo HTTP locale, senza credenziali. Lascia vuoto il percorso per usare solo la stima ARP.',
      'Path examples · /clients or :8080/api/stations. Local HTTP only, without credentials. Omit the path to use ARP estimates only.')),
      el('p',t('Fino a 16 ripetitori. Cancella una riga per rimuoverla. Ogni ripetitore conta come una stazione.',
      'Up to 16 repeaters. Delete a line to remove it. Each repeater counts as one station.')),notice,footer);
    form.onsubmit=e=>{
      e.preventDefault();
      const repeaters={},api={},used=new Set();
      for(const line of input.value.split('\n')){
        if(!line.trim())continue;
        const fields=line.trim().split(/\s+/),mac=fields.shift().toLowerCase();
        const ip=fields.length&&!/^[:/]/.test(fields[0])?fields.shift():'';
        const path=fields.shift()||'';
        if(path){
          const match=path.match(/^(?::([1-9]\d{0,4}))?(?:\/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$/);
          const port=Number(match?.[1]||80);
          if(!match||path.length>48||(port!==80&&(port<1024||port>65535))){
            notice.textContent=t('Percorso locale non valido. Usa ad esempio /clients.','Invalid local path. Try /clients.');return;
          }
          api[mac]=path;
        }
        const extra=fields.length;
        const octets=ip.split('.');
        if(!/^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$/.test(mac)||parseInt(mac,16)%2||
           !parseInt(mac.replaceAll(':',''),16)||Object.hasOwn(repeaters,mac)||extra||
           Object.keys(repeaters).length>=16||(ip&&(used.has(ip)||octets.length!==4||
           octets.some(n=>!/^(0|[1-9]\d{0,2})$/.test(n)||Number(n)>255)||
           [0,127].includes(+octets[0])||+octets[0]>=224))){
          notice.textContent=t('Controlla MAC, IPv4 e righe duplicate.','Check MACs, IPv4 addresses and duplicate lines.');
          return;
        }
        repeaters[mac]=ip;used.add(ip);
      }
      send({action:'repeaters',previous,repeaters,previous_api,api});
    };
    dialog.replaceChildren(title,form);dialog.showModal();
  }
  function configure() {
    const previous=snapshot.config, form=el('form'), fields=el('div',null,'ww-fields');
    const mode=el('select');
    for(const key of ['off','observe','auto']){
      const opt=el('option',msg(key)); opt.value=key; mode.append(opt);
    }
    mode.value=previous.mode;
    const field=(label,node)=>{const l=el('label',label);l.append(node);fields.append(l);};
    field(t('Modalità','Mode'),mode);
    const params=[
      ['interval',t('Intervallo (s)','Interval (s)'),15,600],['minimum',t('Client minimi','Min. clients'),2,16],
      ['failures',t('Controlli falliti','Failed checks'),3,20],['grace',t('Stabilizzazione (s)','Startup (s)'),120,3600],
      ['cooldown',t('Pausa (s)','Cooldown (s)'),60,86400],['hourly',t('Interventi / ora','Actions / hour'),1,6],
      ['log_kib',t('Registro (KiB)','Log (KiB)'),64,8192],['backups',t('File archivio','Rotations'),1,10]
    ];
    for(const [key,text,min,max] of params) {
      const input=el('input');
      Object.assign(input,{type:'number',name:key,min,max,required:true,value:previous[key]});
      field(text,input);
    }
    const refs=el('textarea');
    refs.value=previous.references.join('\n');
    const label=el('label',t('Dispositivi di riferimento · un MAC per riga','References · one MAC per line'));
    label.append(refs);
    const save=el('button',t('Salva','Save'),'btn-sm ww-primary');
    const footer=el('div',null,'ww-actions');
    footer.append(close,save);
    form.append(fields,label,el('p',t('Un solo dispositivo non basta per il recupero automatico. Le modifiche riavviano il periodo di stabilizzazione.',
      'A single device cannot trigger automatic recovery. Changes restart the settling period.')),notice,footer);
    form.onsubmit=e=>{
      e.preventDefault();
      const config={mode:mode.value,references:refs.value.toLowerCase().split(/[\s,]+/).filter(Boolean)};
      for(const [key] of params)config[key]=form.elements[key].valueAsNumber;
      send({action:'settings',config,previous});
    };
    title.textContent=t('Impostazioni watchdog','Watchdog settings');
    notice.textContent='';
    dialog.replaceChildren(title,form); dialog.showModal();
  }
  function confirmRecovery(r){
    title.textContent=t('Riattivare ','Cycle ')+r.iface+'?';
    const action=button(t('Conferma recupero','Confirm recovery'),()=>send({
      action:'recover',iface:r.iface,clients:r.clients,at:r.at,confirm:true}));
    action.classList.add('danger');
    const actions=el('div',null,'ww-actions');actions.append(close,action);
    notice.textContent='';
    dialog.replaceChildren(title,el('p',t('La radio sarà disattivata per 3 secondi. Anche la tua sessione potrebbe cadere. Client interessati',
      'The radio will be disabled for 3 seconds. Your session may disconnect. Affected clients')+' ('+r.associated+')'),
      el('pre',r.clients.join('\n')),notice,actions);
    dialog.showModal();
  }
  function countdown(n){
    const sec=Math.max(0,Math.ceil((Number(n.dataset.until)-Date.now())/1000));
    n.textContent=sec?Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0'):t('In verifica','Checking');
  }
  setInterval(()=>{if(!document.hidden)grid.querySelectorAll('.ww-timer').forEach(countdown);},1000);
  window.wifiWatchLabel=key=>key?msg(key):null;
  function card(r,s){
    if(r.stale)s={...s,stale:true};
    const box=el('article',null,'ww-card');
    const top=el('div',null,'ww-head');
    const paused=s.config.mode==="off"||r.reason==="off";
    const phase=paused?"off":s.stale?'UNKNOWN':r.phase;
    top.append(el('strong',r.iface),el('span',r.freq?r.freq+' MHz':'—'),el('b',msg(phase),'ww-pill '+phase));
    const metrics=el('div',null,'ww-metrics');
    for(const [label,value] of [[t('Associati','Associated'),r.associated],[t('Verificabili','Testable'),r.verifiable],
          [t('Raggiungibili','Reachable'),r.reachable]]){
      const metric=el('div');metric.append(el('b',s.stale||paused?'—':value),el('span',label));metrics.append(metric);
    }
    const d=el('dl');
    const row=(k,v)=>d.append(el('dt',k),el('dd',v));
    row('hostapd · '+(r.bridge||'—'),r.state+' · '+(r.up&&r.forward?'UP':'—'));
    row('ARP / ND',paused||s.stale?'—':r.arp+' / '+r.nd);
    row(t('Ultimo controllo','Last check'),fmt(r.at));
    const why=r.last_anomaly_reason?' · '+msg(r.last_anomaly_reason):'';
    row(t('Ultima anomalia','Last anomaly'),fmt(r.last_anomaly)+why);
    if(!paused&&!s.stale){
      if(r.pending_auth)row(t('In autenticazione','Authenticating clients'),r.pending_auth);
      if(r.incomplete_checks>1)row(t('Letture incomplete di fila','Consecutive incomplete checks'),r.incomplete_checks);
      if(r.repeaters)row(t('Ripetitori · client a valle','Repeaters · downstream clients'),r.repeaters+' · '+r.downstream);
      if(r.repeaters&&r.direct!=null)row(t('Liste dirette','Direct lists'),r.direct+' / '+r.repeaters);
      if(r.ambiguous)row(t('IPv4 ambigui esclusi','Ambiguous IPv4 excluded'),r.ambiguous);
      if(r.missing_references?.length)row(t('Riferimenti senza risposta','Unanswered references'),
        r.missing_references.join(' · '));
    }
    row(t('Recuperi totali','Total recoveries'),r.total);
    row(t('Ultimo intervento','Last recovery'),fmt(r.last_recovery));
    if(r.total)row(msg(r.last_reason),msg(r.result));
    if(!paused&&!s.stale){
      const seconds=r.inhibit==='startup'?s.grace_left:Math.max(0,(r.cooldown||0)-(s.at-r.at||0));
      if(seconds>0){
        const clock=el('dd',null,'ww-timer');
        clock.dataset.until=Date.now()+seconds*1000;
        d.append(el('dt',msg(r.inhibit==='startup'?'startup':'cooldown')),clock);
        countdown(clock);
      }
      if(r.streak||r.pairs||['DEGRADED','SUSPECT'].includes(phase)){
        row(t('Client necessari','Required clients'),s.config.minimum);
        row(t('Verifiche consecutive','Consecutive checks'),(r.streak||0)+' / '+s.config.failures);
        row(t('Coppie ARP osservate','Observed ARP pairs'),r.pairs||0);
      }
      if(r.manual)row(t('Tipo di controllo','Check type'),msg('manual'));
    }
    const note=el('p',paused?msg('off'):s.stale?msg('unavailable'):[msg(r.reason),r.inhibit&&msg(r.inhibit)].filter(Boolean).join(' · '));
    if(phase==='FAILED'&&r.reason==='enable_failed'&&r.inhibit!=='reenable'){
      note.textContent+=' · '+t('Verifica la radio localmente','Check the radio locally');
    }
    const check=button(t('Controlla','Check'),()=>send({action:'check',iface:r.iface}));
    const cycle=button(t('Recupera…','Recover…'),()=>confirmRecovery(r));
    check.disabled=s.stale||s.busy||r.phase==='RECOVERING'||s.config.mode==='off';
    cycle.disabled=check.disabled||s.config.mode!=='auto'||!!r.inhibit||!r.verifiable||!r.complete||!r.ipv4||r.state!=='ENABLED';
    const actions=el('div',null,'ww-actions');
    actions.append(check,cycle);
    box.append(top,metrics,note,d,actions);
    return box;
  }
  async function load(){
    if(loading||document.hidden||dialog.open||window.rP)return;
    loading=true;
    try{
      const {response,text}=await dashboardRead(endpoint);
      if(!response.ok)throw Error();
      const s=JSON.parse(text);
      if(dialog.open)return;
      snapshot=s; settings.disabled=proxies.disabled=false;
      status.textContent=msg(s.config.mode);
      if(s.stale)status.textContent+=' · '+t('Dati scaduti','Stale data');
      const cards=Object.values(s.radios||{}).map(r=>card(r,s));
      const index=[...grid.querySelectorAll('button')].indexOf(document.activeElement);
      grid.replaceChildren(...(cards.length?cards:[el('p',s.config.mode==='off'?msg('off'):msg('unavailable'))]));
      if(index>=0)grid.querySelectorAll('button')[index]?.focus({preventScroll:true});
      history?.render((s.history||[]).map(h=>({
        at:h.at,label:msg(h.result),radio:h.iface,
        detail:[msg(h.reason),h.duration+' s',h.returned+' '+t('raggiungibili','reachable')].join(' · ')
      })));
      if(waiting&&s.last_request?.id===waiting){info.textContent=msg(s.last_request.result);waiting=null;}
    }catch{
      status.textContent=msg('unavailable');settings.disabled=proxies.disabled=true;grid.replaceChildren();
    }finally{loading=false;}
  }
  settings.disabled=proxies.disabled=true;
  window.addEventListener('pdw:refresh',load);
  startDashboardPoll(load,10000);
})();
