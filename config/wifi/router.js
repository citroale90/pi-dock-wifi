/* Same category, CGI, layout controls and authentication as the Wi-Fi observer. */
window.addEventListener('DOMContentLoaded',()=>{
  const {sections,el,button,tr:t}=liveRouter;
  const panel=el('details','pdw-path'),bar=el('summary'),status=el('small','pdw-muted');
  const grid=el('div','pdw-path-grid'),stats=el('div','pdw-line pdw-muted'),hint=el('p','pdw-muted');
  const setup=el('details'),fields=el('div','pdw-path-form'),notice=el('p','pdw-muted');
  const tools=el('div','pdw-controls'),decision=el('div','pdw-controls'),copies=el('select');
  bar.append(el('strong',null,t('Diagnostica di rete','Network diagnostics')),status);
  notice.setAttribute('role','status');
  panel.id='pdw-router';panel.append(bar,grid,stats,hint,notice,decision,setup);
  sections.get('overview').append(panel);
  const api='/cgi-bin/wifi.sh',inputs={},clock=seconds=>new Date(seconds*1000).toLocaleString();
  let view,dirty=false,sending=false,serial=0;
  const labels={wifi:'Wi-Fi',bridge:'Bridge',dhcp:'DHCP',dns:'DNS',pihole:'Pi-hole',route:t('Rotta WAN','WAN route'),
    gateway:'Gateway',modem:t('API modem','Modem API'),internet:'Internet',secondary:t('Riserva','Backup')};
  const intro=t('Modifica solo router.conf. La configurazione originale rimane intatta.',
    'Only router.conf changes. Original configuration files stay intact.');
  setup.append(el('summary',null,t('Impostazioni e copie locali','Settings and local backups')),
    el('p','pdw-muted',intro),fields,tools);
  function field(key,title,options,placeholder=''){
    const box=el('label'),i=el(options?'select':'input');i.name=key;i.id='pdw-'+key;
    if(options)for(const [v,label] of options)i.add(new Option(label,v));
    else {i.placeholder=placeholder;i.maxLength=320;i.autocomplete='off';i.spellcheck=false;}
    i.oninput=()=>{dirty=true;apply.disabled=false;};inputs[key]=i;box.append(el('span',null,title),i);fields.append(box);
  }
  const yn=[['no',t('No','No')],['yes',t('Sì','Yes')]];
  function title(text,description){
    fields.append(el('strong',null,text),el('small','pdw-muted',description));
  }
  title('Firewall',t('Le eccezioni WAN richiedono il profilo autonomo. Separare le voci con virgole.',
    'Inbound exceptions require standalone mode. Separate entries with commas.'));
  field('profile',t('Profilo','Profile'),[['behind-modem',t('Dietro il modem','Behind modem')],['standalone',t('Autonomo','Standalone')]]);
  field('block',t('Blocca Internet per','Block Internet for'),null,'192.0.2.25');
  field('services',t('WAN → router','WAN → router'),null,'tcp/443');
  field('forwards','WAN → LAN',null,'udp/51820');
  title(t('Amministrazione','Administration'),t('HTTPS richiede un certificato locale. Conferma dalla nuova porta prima di chiudere HTTP.',
    'HTTPS needs a local certificate. Confirm on the new port before closing HTTP.'));
  field('admin',t('Reti ammesse','Allowed networks'),null,t('Accesso attuale','Existing access'));
  field('https',t('Porta HTTPS · 0 disattiva','HTTPS port · 0 disables'));
  field('tls_only',t('Solo HTTPS','HTTPS only'),yn);
  title(t('Sonde facoltative','Optional probes'),t('Senza destinazioni esterne si controlla solo la rete locale.',
    'Leave external targets blank for local checks only.'));
  field('interval',t('Intervallo in secondi','Interval in seconds'));
  field('probes','ICMP',null,'192.0.2.10,192.0.2.11');
  field('lookup',t('Nome da risolvere','DNS lookup'),null,'example.org');
  field('modem',t('API sul gateway','Gateway API'),null,'8080/healthz');
  field('backup',t('Seconda WAN','Secondary WAN'),null,'eth1');
  field('failover',t('Commutazione automatica','Automatic failover'),yn);
  copies.setAttribute('aria-label',t('Copie di router.conf','Backups of router.conf'));
  const config=()=>Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value.trim()]));
  const apply=button(t('Prova per 120 s','Try for 120 s'),()=>send('apply',{config:config()}));
  const reset=button(t('Rileggi','Reload'),()=>{dirty=false;load();});
  const save=button(t('Crea copia','Back up'),()=>send('save'));
  const restore=button(t('Prova copia','Try backup'),()=>send('restore',{copy:copies.value}));
  tools.append(apply,reset,save,copies,restore);
  const confirm=button(t('Conferma','Confirm'),()=>send('confirm'));
  const cancel=button(t('Ripristina','Revert'),()=>send('cancel'));
  const left=el('strong');
  decision.append(left,confirm,cancel);
  const results={confirmed:t('Modifica confermata','Change confirmed'),reverted:t('Configurazione precedente ripristinata','Previous settings restored'),
    error:t('Prova fallita. Impostazioni ripristinate.','Trial failed. Previous settings restored.')};
  function render(v){
    const d=v.diagnostics||{},old=!d.at||Date.now()/1000-d.at>Math.max(120,Number(v.config.interval)*2);
    status.textContent=d.at?(old?t('Dati scaduti','Stale data'):new Date(d.at*1000).toLocaleTimeString()):t('In attesa','Waiting');
    const checks=d.checks||{};
    grid.replaceChildren(...Object.entries(labels).map(([k,name])=>{
      const value=old?null:checks[k],box=el('div');
      box.dataset.state=value==null?'na':value?'ok':'warn';
      box.append(el('span',null,name),el('b',null,value==null?'—':value?'OK':t('Verifica','Check')));
      return box;
    }));
    const parts=[];
    for(const [k,name,unit] of [['conntrack','Conntrack','%'],['gateway_ms','Gateway',' ms'],['latency','WAN',' ms'],['extra',t('Δ sotto carico','Loaded Δ'),' ms'],['rate','WAN',' Mbps']]){
      if(Number.isFinite(d[k]))parts.push(name+' '+d[k]+unit);
    }
    for(const [n,c] of Object.entries(d.channels||{}))parts.push(n+' · '+c.freq+' MHz · '+c.busy+'%'+(c.crowded?t(' occupato',' busy'):''));
    stats.textContent=old?'':parts.join('   /   ');
    hint.textContent=t('— indica un dato assente o una sonda disattivata. Il gateway può ignorare ICMP.',
      '— means unavailable or disabled. The gateway may ignore ICMP.');
    if(v.trial){panel.open=true;dirty=false;}
    if(!dirty){
      for(const [k,i] of Object.entries(inputs))i.value=(v.candidate||v.config)[k];
      apply.disabled=true;
      const chosen=copies.value;
      if(JSON.stringify(v.copies)!==copies.dataset.items){
        copies.replaceChildren(...v.copies.map(k=>new Option(clock(Number(k.split('.')[0])/1e9),k)));
        copies.dataset.items=JSON.stringify(v.copies);
        if(v.copies.includes(chosen))copies.value=chosen;
      }
    }
    const waiting=v.trial==='trial';
    decision.hidden=!waiting;confirm.disabled=cancel.disabled=!waiting;
    left.textContent=v.seconds+' s';
    setup.hidden=!!v.trial||!v.ready;
    copies.hidden=restore.hidden=!v.copies.length;
    const requireTLS=v.candidate?.https!=='0'&&v.candidate?.https!==v.config.https;
    confirm.disabled=waiting&&requireTLS&&location.protocol!=='https:'&&!v.demo;
    notice.textContent=!v.ready?t('Supervisore non disponibile','Supervisor unavailable'):
      waiting?(requireTLS?t('Riapri in HTTPS sulla porta ','Reopen over HTTPS on port ')+v.candidate.https:
      t('Conferma solo se la rete funziona.','Confirm only if connectivity works.')):
      v.trial?t('Aggiornamento in corso…','Updating…'):results[v.result]||'';
  }
  async function load(){
    if(sending||document.hidden)return;
    const token=++serial;
    try{
      const r=await dashboardRead(api+'?view=router');
      if(!r.response.ok)throw Error();
      const v=JSON.parse(r.text);
      if(token!==serial)return;
      if(dirty&&view&&v.revision!==view.revision){apply.disabled=true;notice.textContent=t('Modifica esterna. Premi Rileggi.','External change. Press Reload.');return;}
      view=v;render(v);
    }catch{status.textContent=t('Non disponibile','Unavailable');}
  }
  async function send(op,extra={}){
    if(!view||sending)return;
    if(['apply','restore'].includes(op)&&!window.confirm(t('Provare queste impostazioni? Se perdi accesso, attendi il ripristino automatico.',
      'Try these settings? If you lose access, wait for automatic rollback.')))return;
    sending=true;serial++;
    try{
      const r=await fetch(api,{method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Request':'1'},
        body:JSON.stringify({action:'router',op,...extra,id:view.id,revision:view.revision})});
      if(!r.ok)throw Error();
      dirty=false;sending=false;await load();
    }catch{
      notice.textContent=t('Verifica i valori e rileggi lo stato prima di riprovare.',
        'Check the values and reload the current state before retrying.');
    }finally{sending=false;}
  }
  panel.ontoggle=()=>{if(panel.open)load();};
  let last=0;
  startDashboardPoll(()=>{if(view?.trial||(!dirty&&Date.now()-last>(panel.open?15000:60000))){last=Date.now();return load();}},1000);
});
