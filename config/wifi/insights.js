/* Additive dashboard features. Only display preferences can be written here. */
window.wifiDetails=(()=>{
  'use strict';
  const {sections,el,button,read,save,tr:t}=liveRouter;
  const locale=t('it-IT','en-GB'),api='/cgi-bin/wifi.sh';
  const stamp=at=>at?new Date(at*1000).toLocaleString(locale,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—';
  const number=(v,unit='')=>Number.isFinite(v)?v.toLocaleString(locale,{maximumFractionDigits:2})+unit:'—';
  const duration=v=>Number.isFinite(v)?Math.floor(v/3600)+'h '+Math.floor(v%3600/60)+'m '+v%60+'s':'—';
  const text=(node,value)=>{if(node.textContent!==value)node.textContent=value;};
  let data={},revision=0;
  const alias=mac=>data.aliases?.[mac]||'';
  const name=mac=>alias(mac)||data.known?.[mac]?.hostname||mac;
  const labels={
    rx:['RX',' Mbps'],tx:['TX',' Mbps'],busy:[t('Canale occupato','Channel busy'),' %'],
    noise:[t('Rumore','Noise'),' dBm'],temperature:[t('Radio','Radio'),' °C'],
    latency:[t('ARP mediano','Median ARP'),' ms'],airtime:['Airtime',' %'],
    retries:[t('Ritentativi Δ','Retry Δ'),''],failed:[t('TX fallite Δ','Failed TX Δ'),''],
    count:[t('Associati','Associated'),''],cpu:['CPU',' %'],ram:['RAM',' %'],board:['SoC',' °C']
  };
  const states={active:t('Risponde','Responding'),sleep:t('Risparmio energetico','Power saving'),
    ambiguous:t('Più corrispondenze IPv4 · escluso dal recupero','Ambiguous IPv4 mapping · excluded from recovery'),
    idle:t('Inattivo','Idle'),unanswered:t('Senza risposta','No reply'),unverified:t('Da verificare','Unverified')};
  const kinds={join:t('Connessione','Joined'),leave:t('Disconnessione','Left'),roam:'Roaming',
    AUTHENTICATING:t('Autenticazione','Authenticating'),
    start:t('Avvio recupero','Recovery started'),finish:t('Fine recupero','Recovery finished'),
    cooldown_start:t('Inizio pausa','Cooldown started'),cooldown_end:t('Fine pausa','Cooldown ended'),
    DEGRADED:t('Degradata','Degraded'),HEALTHY:t('Regolare','Healthy'),UNKNOWN:t('Dati insufficienti','Insufficient data'),
    SUSPECT:t('Sospetta','Suspect'),BLOCKED:t('Blocco','Stall'),FAILED:t('Fallimento','Failure')};
  const describe=value=>window.wifiWatchLabel?.(value)||value;
  function select(label,values){
    const node=el('select');node.setAttribute('aria-label',label);
    for(const [key,caption] of values)node.add(new Option(caption,key));
    return node;
  }
  function chart(points,label){
    const valid=points.filter(p=>p.every(Number.isFinite));
    if(valid.length<2)return el('small','pdw-muted',t('In raccolta','Collecting'));
    const low=Math.min(...valid.map(p=>p[1])),high=Math.max(...valid.map(p=>p[1]));
    const begin=points[0][0],span=Math.max(1,points.at(-1)[0]-begin);
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 300 44');svg.setAttribute('preserveAspectRatio','none');
    svg.setAttribute('role','img');svg.setAttribute('aria-label',label+' · '+number(low)+' – '+number(high));
    const path=document.createElementNS(svg.namespaceURI,'path');
    let d='',pen='M';
    const gaps=points.slice(1).map((p,i)=>p[0]-points[i][0]).sort((a,b)=>a-b);
    const gap=Math.max(1,gaps[Math.floor(gaps.length/2)])*2.5;
    points.forEach(([at,v],i)=>{
      if(!Number.isFinite(v)){pen='M';return;}
      if(i&&at-points[i-1][0]>gap)pen='M';
      d+=pen+((at-begin)*298/span+1).toFixed(2)+' '+(high===low?22:40-(v-low)*36/(high-low)).toFixed(2);
      pen='L';
    });
    path.setAttribute('d',d);path.setAttribute('vector-effect','non-scaling-stroke');
    svg.append(path);return svg;
  }
  const dialog=el('dialog','pdw-edit');document.body.append(dialog);
  function edit(mac,original){
    const previous=mac?alias(mac):data.days;
    const label=mac?t('Nome visualizzato','Display name'):t('Giorni di storico','History in days');
    const form=el('form'),input=el('input'),note=el('p','pdw-muted'),alert=el('p','pdw-error');
    alert.setAttribute('role','alert');input.setAttribute('aria-label',label);
    if(mac){
      input.maxLength=48;input.placeholder=original||mac;
      note.textContent=t('Solo nel pannello. Lascia vuoto per tornare al nome originale.','Dashboard only. Clear to restore the original name.')+' '+(original||'—')+' · '+mac;
    }else{
      input.type='number';input.min=0;input.max=90;input.required=true;
      note.textContent=t('Da 0 a 90 giorni. Zero cancella lo storico client ed eventi al prossimo controllo. Alias e registro di sicurezza restano.','0 to 90 days. Zero clears clients and events on the next check. Aliases and safety records remain.');
    }
    input.value=previous;
    const submit=el('button','btn-sm primary',t('Salva','Save'));submit.type='submit';
    const actions=el('div','pdw-line');
    actions.append(button(t('Annulla','Cancel'),()=>dialog.close()),submit);
    form.append(el('h3',null,label),note,input,alert,actions);
    dialog.replaceChildren(form);dialog.showModal();input.focus();
    form.onsubmit=async e=>{
      e.preventDefault();submit.disabled=true;
      try{
        const body=mac?{action:'alias',mac,alias:input.value,previous}:{action:'retention',days:input.valueAsNumber,previous};
        const res=await fetch(api,{method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},
          body:JSON.stringify(body),signal:AbortSignal.timeout(6000)});
        if(!res.ok)throw Error();
        const saved=await res.json();
        if(!saved.saved)throw Error();
        revision++;data.aliases=saved.aliases;data.days=saved.days;
        if(!saved.days){data.known={};data.events=[];}
        if(dialog.contains(form))dialog.close();
        draw();load();
      }catch{alert.textContent=t('Salvataggio non confermato. Aggiorna i dati prima di riprovare.','Save not confirmed. Refresh before retrying.');}
      finally{submit.disabled=false;}
    };
  }
  function repeater(x,associated){
    const sample=data.devices?.[x.mac];
    if(data.stale||!sample?.repeater||sample.iface!==x.iface||
       (Number.isFinite(x.age)&&x.age<sample.age))return null;
    const g=sample.repeater,children=g.children.filter(c=>!associated.has(c.mac));
    const excluded=g.children.length-children.length;
    return {...g,children,ip:sample.ip,count:g.count-excluded,uncertain:(g.uncertain||0)+excluded};
  }
  function downstream(cell,group){
    const rows=group?.children||[];
    const key=JSON.stringify(group);
    if(cell.proxyKey===key)return;
    cell.proxyKey=key;
    cell.proxy.replaceChildren();
    cell.proxy.hidden=!group;
    if(!group)return;
    const direct=group.source==='direct',bridge=group.bridge||{};
    const title=direct?t('Associati al ripetitore','Associated with repeater'):t('Stima ARP e DHCP','ARP and DHCP estimate');
    cell.proxy.append(el('strong',null,title+(direct?' · '+stamp(group.at):'')));
    if(group.error){
      const reason={stale:t('Lista non aggiornata','List not current'),identity:t('Identità non confermata','Identity unconfirmed'),
        timeout:t('Tempo scaduto','Timed out'),invalid:t('Lista non valida','Invalid list')}[group.error]||t('API non disponibile','API unavailable');
      cell.proxy.append(el('span','pdw-api-note',reason));
    }
    const list=el('ul');
    for(const child of rows){
      const li=el('li'),identity=child.hostname||child.mac;
      li.append(el('b',null,identity),el('span',null,child.ip||t('IP in attesa','IP pending')),
        el('span','pdw-muted',child.hostname?child.mac:''));
      if(direct)li.append(el('span','pdw-dbm',number(child.rssi,' dBm')));
      else if(child.stale)li.append(el('span','pdw-muted',t('In cache','Cached')));
      list.append(li);
    }
    cell.proxy.append(list);
    if(!rows.length)cell.proxy.append(el('p','pdw-muted',
      direct&&!group.uncertain?t('Nessun client associato','No associated clients'):t('Nessun client verificabile','No verified clients')));
    if(direct&&Object.keys(bridge).length){
      const grid=el('dl','pdw-stats');
      for(const [key,label] of [['ready','Bridge'],['forwarding',t('Inoltro','Forwarding')],['hooks_healthy',t('Intercettazione','Hooks')],
          ['channel',t('Canale','Channel')],['tx_fail',t('Errori TX','TX errors')],['reconnects',t('Riconnessioni','Reconnects')],
          ['ap_to_sta','AP → STA'],['sta_to_ap','STA → AP']]){
        const v=bridge[key];if(v==null)continue;
        const item=el('div'),isFlag=typeof v==='boolean';
        item.append(el('dt',null,label),el('dd',v===false?'pdw-api-note':null,isFlag?(v?'OK':t('Inattivo','Inactive')):number(v)));
        grid.append(item);
      }
      cell.proxy.append(grid);
    }
    const note=direct?t('Una sola stazione per il watchdog. Il segnale è misurato dal ripetitore.',
      'One station for the watchdog. Signal strength is measured by the repeater.'):
      t('Una sola stazione Wi-Fi. Le voci in cache possono riguardare dispositivi disconnessi.',
      'One Wi-Fi station. Cached entries may include disconnected devices.');
    const extra=group.count>rows.length?' '+t('Mostrati i primi 64.','Showing the first 64.'):'';
    const unknown=group.uncertain?' '+t('Voci escluse','Excluded entries')+' · '+group.uncertain:'';
    cell.proxy.append(el('p','pdw-muted',note+extra+unknown));
  }
  function populate(cell,x){
    const mac=x.mac;
    const raw=data.devices?.[mac];
    const p=!data.stale&&raw?.iface===x.iface&&!(Number.isFinite(x.age)&&x.age<raw.age)&&(!x.ip||!raw.ip||raw.ip===x.ip)?raw:{};
    const known=data.known?.[mac]||{};
    const moved=data.events?.find(e=>e.kind==='roam'&&e.mac===mac);
    if(!cell.fields){
      const head=el('div','pdw-line'),grid=el('dl','pdw-stats');
      cell.source=el('span','pdw-muted');
      cell.edit=button(t('Modifica nome','Edit name'),()=>edit(mac,cell.original));
      head.append(cell.source,cell.edit);
      cell.fields=new Map();
      cell.plot=el('div','pdw-plot');
      cell.proxy=el('div','pdw-downstream');
      cell.grid=grid;cell.append(head,cell.proxy,grid,cell.plot);
    }
    downstream(cell,x.proxy);
    cell.original=x.original;cell.edit.disabled=!data.aliases;
    const src={reservation:'dnsmasq',dhcp:'DHCP',hosts:'hosts'};
    text(cell.source,(src[x.hostname_source]||t('Nome originale','Original name'))+' · '+(x.original||'—'));
    const now=new Date(),date=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
    const usage=prefix=>{
      const rows=Object.entries(known.usage||{}).filter(([k])=>k.startsWith(prefix));
      if(!rows.length)return '—';
      return [0,1].map(i=>number(rows.reduce((n,[,pair])=>n+pair[i],0)/1e6)).join(' / ')+' MB';
    };
    const metrics=[
      [t('Connettività','Connectivity'),states[p.status]||'—'],
      [t('Connesso da','Connected for'),duration(x.age??p.age)],
      ['RX / TX · Mbps',number(x.rx_live??p.rx)+' / '+number(x.tx_live??p.tx)],
      [t('Oggi · RX / TX','Today · RX / TX'),usage(date)],
      [t('Mese · giorni conservati','Month · retained days'),usage(date.slice(0,7))],
      ['PHY RX / TX · Mbps',number(p.rx_phy)+' / '+number(p.tx_phy)],
      [t('Standard rilevato','Observed standard'),p.standard||'—'],
      ['Power save',p.power==null?'—':p.power?'ON':'OFF'],
      [t('Ritentativi / fallite','Retries / failed'),number(p.retries)+' / '+number(p.failed)],
      ['Airtime',number(p.airtime,' %')],
      [t('Ultima risposta ARP','Last ARP reply'),stamp(p.last_arp||known.last_arp)],
      [t('Tempo ARP','ARP time'),number(p.arp_ms,' ms')],
      ['Roaming',moved?(moved.origin.includes(':')?name(moved.origin):moved.origin)+' → '+(moved.iface.includes(':')?name(moved.iface):moved.iface)+' · '+stamp(moved.at):'—'],
      [t('Campione radio','Radio sample'),stamp(data.at)]
    ];
    for(const [title,value] of metrics){
      let field=cell.fields.get(title);
      if(!field){
        const wrap=el('div');field=el('dd');wrap.append(el('dt',null,title),field);
        cell.fields.set(title,field);cell.grid.append(wrap);
      }
      text(field,value);
    }
    if(cell.time!==data.at||cell.days!==data.days){
      cell.time=data.at;cell.days=data.days;
      const signal=known.signal||[];
      cell.plot.replaceChildren();
      if(signal.length>1)cell.plot.append(el('small',null,t('Segnale','Signal')+' · dBm'),chart(signal,'RSSI'));
    }
  }

  const panel=el('section','pdw-insights'),top=el('div','pdw-line'),stampNode=el('small','pdw-muted');
  const controls=el('div','pdw-controls'),radios=el('div','pdw-radios');
  const win=select(t('Periodo','Time range'),[[300,'5 min'],[3600,'1 h'],[86400,'24 h']]);
  const metric=select(t('Grafico','Chart'),Object.entries(labels).map(([k,v])=>[k,v[0]]));
  win.value=['300','3600','86400'].includes(read('range'))?read('range'):'300';
  metric.value=Object.hasOwn(labels,read('metric'))?read('metric'):'busy';
  const choices=el('details','pdw-choices');
  choices.append(el('summary',null,t('Indicatori','Indicators')));
  const defaults=['rx','tx','busy','noise','latency','temperature'];
  const chosen=new Set(Array.isArray(read('kpis'))?read('kpis'):defaults);
  for(const [key,[label]] of Object.entries(labels)){
    const row=el('label'),check=el('input');check.type='checkbox';check.checked=chosen.has(key);
    check.onchange=()=>{check.checked?chosen.add(key):chosen.delete(key);save('kpis',[...chosen]);drawRadios();};
    row.append(check,document.createTextNode(label));choices.append(row);
  }
  const exportBtn=button(t('Esporta anonimo','Anonymous export'),()=>{
    // Strict allowlist. Never serialize the raw diagnostics or arbitrary strings.
    const rows=Object.values(data.series||{}).map((points,i)=>({radio:i+1,samples:points.map(p=>{
      const sample={secondsAgo:data.at-p.at};
      for(const key of Object.keys(labels))if(Number.isFinite(p[key]))sample[key]=p[key];
      return sample;
    })}));
    const a=el('a');a.download='wifi.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify({windowSeconds:Number(win.value),rows})],{type:'application/json'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
  exportBtn.disabled=true;
  top.append(el('strong',null,t('Qualità Wi-Fi','Wi-Fi quality')),stampNode);
  controls.append(metric,win,exportBtn);
  panel.append(top,controls,choices,radios);
  sections.get('overview').append(panel);
  win.onchange=()=>{save('range',win.value);data.period=null;drawRadios();load();};
  metric.onchange=()=>{save('metric',metric.value);drawRadios();};
  function drawRadios(){
    radios.replaceChildren();
    if(data.error||!data.at||Number(win.value)!==data.period){
      stampNode.textContent=t('In attesa di dati','Waiting for data');exportBtn.disabled=true;return;
    }
    stampNode.textContent=(data.stale?t('Ultimi dati','Last data'):t('Campione','Sample'))+' · '+stamp(data.at);
    const k=metric.value,[caption,unit]=labels[k];
    exportBtn.disabled=!Object.values(data.series||{}).some(p=>p.length);
    for(const iface of new Set([...Object.keys(data.radios||{}),...Object.keys(data.series||{})])){
      const values=data.radios?.[iface]||{},points=data.series?.[iface]||[];
      const article=el('article'),title=el('div','pdw-line');
      title.append(el('b',null,iface),el('span','pdw-muted',number(values.freq,' MHz')));
      const grid=el('dl','pdw-stats');
      for(const [key,[label,suffix]] of Object.entries(labels)){
        if(!chosen.has(key))continue;
        const pack=el('div');pack.append(el('dt',null,label),el('dd',null,number(values[key],suffix)));grid.append(pack);
      }
      const plot=el('div','pdw-plot'),line=el('div','pdw-line');
      const series=points.map(p=>[p.at,p[k]]),nums=series.map(x=>x[1]).filter(Number.isFinite);
      line.append(el('b',null,caption),el('span','pdw-muted',nums.length?number(Math.min(...nums))+' – '+number(Math.max(...nums),unit):'—'));
      plot.append(line,chart(series,caption));
      article.append(title,grid,plot);radios.append(article);
    }
  }

  // Use the traffic chart frame and the connected clients table for all histories.
  function historyPanel(title,columns,emptyText,controls){
    const panel=el('details','pdw-history'),card=el('div','chart-container');
    const scroll=el('div','pdw-scroll'),table=el('table'),head=table.createTHead().insertRow();
    const body=table.createTBody(),empty=el('p','pdw-muted',emptyText);
    table.setAttribute('aria-label',title);
    for(const label of columns){
      const th=el('th',null,label);th.scope='col';head.append(th);
    }
    if(controls)card.append(controls);
    scroll.append(table,empty);card.append(scroll);
    panel.append(el('summary',null,title),card);
    function render(rows){
      table.hidden=!rows.length;empty.hidden=!!rows.length;
      body.replaceChildren(...rows.map(({at,label,radio,detail,kind,severity})=>{
        const row=el('tr','pdw-logrow');
        if(kind)row.dataset.kind=kind;
        if(severity)row.dataset.severity=severity;
        for(const value of [stamp(at),label,radio,detail])row.insertCell().append(value||'—');
        return row;
      }));
    }
    return {panel,render};
  }
  const historyBar=el('div','pdw-controls');
  const knownSearch=el('input');knownSearch.type='search';knownSearch.placeholder=t('Nome o MAC','Name or MAC');
  knownSearch.setAttribute('aria-label',knownSearch.placeholder);
  const retention=button(t('Conservazione','Retention'),()=>edit(null));retention.disabled=true;
  historyBar.append(knownSearch,retention);
  const {panel:history,render:showKnown}=historyPanel(t('Dispositivi conosciuti','Known devices'),
    [t('Ultima attività','Last seen'),t('Dispositivo','Device'),'Radio','MAC'],
    t('Nessun dispositivo','No devices'),historyBar);
  sections.get('stations').append(history);
  function drawKnown(){
    if(!history.open)return;
    const q=knownSearch.value.trim().toLowerCase();
    const rows=[];
    for(const mac of new Set([...Object.keys(data.known||{}),...Object.keys(data.aliases||{})])){
      const device=data.known?.[mac]||{};
      if(q&&![mac,alias(mac),device.hostname].some(s=>s?.toLowerCase().includes(q)))continue;
      const link=button(name(mac),()=>edit(mac,device.hostname),'pdw-link');
      rows.push({at:device.seen,label:link,radio:device.iface,detail:mac});
    }
    showKnown(rows);
  }
  history.ontoggle=knownSearch.oninput=drawKnown;
  const filters=el('div','pdw-controls');
  const level=select(t('Gravità','Severity'),[['',t('Tutti i livelli','All levels')],['info','Info'],['warning',t('Avvisi','Warnings')],['error',t('Errori','Errors')]]);
  const radioFilter=select('Radio',[['',t('Tutte le radio','All radios')]]);
  const type=select(t('Evento','Event'),[['',t('Tutti gli eventi','All events')]]);
  const query=el('input');query.type='search';query.placeholder=knownSearch.placeholder;
  query.setAttribute('aria-label',query.placeholder);
  filters.append(radioFilter,type,level,query);
  const count=el('span','pdw-clients');
  const {panel:events,render:showEvents}=historyPanel(t('Eventi Wi-Fi','Wi-Fi events'),
    [t('Data e ora','Date and time'),t('Evento','Event'),'Radio',t('Dispositivo o dettaglio','Device or detail')],
    t('Nessun evento','No events'),filters);
  events.classList.add('pdw-events');
  events.querySelector('summary').append(count);
  const logSec=sections.get('log');logSec.querySelector('.section-title').after(events);
  function drawEvents(){
    if(!events.open)return;
    const location=id=>id?.includes(':')?name(id):id;
    const stream=data.events||[],q=query.value.trim().toLowerCase();
    for(const [sel,key] of [[radioFilter,'iface'],[type,'kind']]){
      const values=[...new Set(stream.map(e=>e[key]))].sort();
      if(sel.value&&!values.includes(sel.value))values.push(sel.value);
      if(JSON.stringify(values)===sel.dataset.list)continue;
      sel.dataset.list=JSON.stringify(values);const old=sel.value;
      sel.length=1;
      for(const value of values)sel.add(new Option(key==='kind'?kinds[value]||value:location(value),value));
      sel.value=old;
    }
    const rows=[];
    for(const e of stream){
      if((radioFilter.value&&![e.iface,e.origin].includes(radioFilter.value))||
          (type.value&&type.value!==e.kind)||(level.value&&level.value!==e.severity)||
          (q&&![e.mac,name(e.mac),data.known?.[e.mac]?.hostname].some(s=>s?.toLowerCase().includes(q))))continue;
      const path=e.origin?location(e.origin)+' → '+location(e.iface):location(e.iface);
      const detail=[name(e.mac),describe(e.reason),describe(e.hold)].filter(Boolean).join(' · ');
      rows.push({at:e.at,kind:e.kind,severity:e.severity,
        label:el('strong',null,kinds[e.kind]||e.kind),radio:path,detail});
    }
    text(count,rows.length===stream.length?String(rows.length):rows.length+' / '+stream.length);
    showEvents(rows);
  }
  events.ontoggle=query.oninput=radioFilter.onchange=type.onchange=level.onchange=drawEvents;
  function draw(){
    retention.disabled=!Number.isInteger(data.days)||!!data.error;
    retention.textContent=t('Conservazione','Retention')+(Number.isInteger(data.days)?' · '+data.days+' '+t('giorni','days'):'');
    drawRadios();drawEvents();drawKnown();
    if(typeof allC!=='undefined'&&Array.isArray(allC)&&allC.length)rCT(allC);
  }
  async function load(){
    const seq=++revision,range=win.value;
    try{
      const result=await dashboardRead(api+'?view=insights&window='+range);
      if(seq!==revision)return;
      if(!result.response.ok)throw Error();
      const model=JSON.parse(result.text);
      if(!Number.isInteger(model.days))throw Error();
      data={...model,period:Number(range)};
    }catch{
      if(seq!==revision)return;
      data={...data,error:true,stale:true,devices:{},radios:{}};
    }
    draw();
  }
  window.addEventListener('pdw:refresh',load);
  window.addEventListener('DOMContentLoaded',()=>startDashboardPoll(load,15000));
  return {alias,populate,repeater,historyPanel};
})();
