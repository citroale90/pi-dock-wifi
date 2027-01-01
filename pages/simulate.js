// No fallback to a network transport. State lives only in this page.
(() => {
  const {stats, info, status} = sample;
  const interfaces = Object.keys(stats.wifi);
  const it = document.documentElement.lang === 'it';
  const t = (en,italian) => it ? italian : en;
  const now = () => Math.floor(Date.now()/1000);
  const start = now();
  const shift = start-sample.at;
  const wave = x => Math.sin(x/6)*0.45+Math.cos(x/3)*0.15+1;
  const round = x => Math.round(x*10)/10;
  const response = body => new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}});
  const controls = {};
  const history = [];
  const traffic = [[0,0],[0,0]];
  const rows = Object.values(stats.clients).flat();
  const base = structuredClone(rows);
  let pairedUntil = 0, last = performance.now()-1000;
  function log(s,at=now()) {
    history.push(new Date(at*1000).toLocaleTimeString(it?'it-IT':'en-GB')+'  '+s);
    if(history.length>60) history.shift();
  }
  for(const event of info.events) event.at+=shift;
  for(const c of rows) {
    const known=info.known[c.mac];
    known.seen=start;
    for(const point of known.signal) point[0]+=shift;
    info.devices[c.mac].last_arp=start-8;
  }
  for(const [i,name] of interfaces.entries()){
    controls[name]={deny_enabled:false,deny_list:i?[]:['02:00:00:00:00:fe']};
    log('hostapd  '+name+'  AP-ENABLED',start-3600+i);
    const point=info.radios[name];
    info.series[name]=Array.from({length:121},(_,k)=>({...point,at:start-(120-k)*30,
      busy:Math.round(point.busy*wave(k)),tx:round(point.tx*wave(k)),rx:round(point.rx*wave(k+4)),
      latency:round(point.latency*wave(k+2)),temperature:round(point.temperature+wave(k))}));
    const r=status.radios[name];
    r.at=start;
    if(i){
      Object.assign(r,{last_anomaly:start-7320,last_recovery:start-7200,total:1,last_reason:'arp_pattern',result:'restored'});
      status.history.push({at:r.last_recovery,iface:name,reason:'arp_pattern',result:'restored',duration:18,returned:4});
    }
  }
  log('dnsmasq  DHCPACK 192.0.2.20 notebook',start-300);
  log('watchdog  wlan0  3/3 ARP OK',start-28);
  log('watchdog  wlan1  4/4 ARP OK',start-27);
  function refreshStats(){
    const elapsed=now()-start;
    const dt=(performance.now()-last)/1000;
    last=performance.now();
    stats.cpu=round(13*wave(elapsed));
    stats.temp=round(47+2*wave(elapsed/4));
    stats.ram=round(30+wave(elapsed/9));
    rows.forEach((c,j)=>{
      const b=base[j];
      c.age=b.age+elapsed;
      c.rssi=b.rssi+Math.round(4*(wave(j*4+elapsed/2)-1));
      c.tx_live=round(b.tx_live*wave(elapsed+j));
      c.rx_live=round(b.rx_live*wave(elapsed+2*j));
      Object.assign(info.devices[c.mac],{age:c.age,signal:c.rssi,last_arp:now()-elapsed%30});
      if(info.known[c.mac])info.known[c.mac].seen=now();
    });
    interfaces.forEach((name,i)=>{
      const radio=stats.wifi[name], p=info.radios[name], q=info.series[name];
      radio.temp=round((i?51:48)+wave(elapsed/5));
      for(const [j,key] of ['rx','tx'].entries()){
        p[key]=round(stats.clients[name].reduce((n,c)=>n+c[key+'_live'],0));
        radio[key]=Math.round(traffic[i][j]+=dt*p[key]*125000);
      }
      Object.assign(p,{at:now(),busy:Math.round((i?24:30)*wave(elapsed)),temperature:radio.temp});
      if(now()-q.at(-1).at>=30){q.push({...p});q.shift();log('watchdog  '+name+'  ARP OK');}
    });
    return response(stats);
  }
  const parent=Object.keys(status.repeater_api)[0];
  const example=structuredClone(info.devices[parent].repeater);
  let scenario='live',moved=false;
  function refreshRepeaters(){
    const direct=status.repeater_api[parent]==='/clients';
    const roam=direct&&scenario==='roam';
    const child=example.children[1],iface=interfaces[1],r=status.radios[iface];
    if(roam!==moved){
      if(roam){
        const c={...child,age:900,rx_live:.32,tx_live:.18,ip_source:'lease',ip_confirmed:true};
        stats.clients[iface].push(c);r.clients.push(child.mac);
        info.devices[child.mac]={iface,ip:child.ip,status:'active',age:900,signal:child.rssi,last_arp:now()};
      }else{
        stats.clients[iface]=stats.clients[iface].filter(c=>c.mac!==child.mac);
        r.clients=r.clients.filter(m=>m!==child.mac);delete info.devices[child.mac];
      }
      if(info.days)info.events.unshift({kind:'roam',severity:'info',mac:child.mac,origin:roam?parent:iface,
        iface:roam?iface:parent,at:now(),relay:true});
      const n=r.clients.length;
      stats.wifi[iface].info.client_count=info.radios[iface].count=n;
      r.associated=r.verifiable=r.reachable=r.arp=r.ipv4=n;moved=roam;
    }
    for(const radio of Object.values(status.radios)){
      radio.repeaters=radio.direct=radio.downstream=0;
      for(const mac of radio.clients){
        const device=info.devices[mac];
        delete device.repeater;
        if(!Object.hasOwn(status.config.repeaters,mac))continue;
        const ip=stats.clients[radio.iface].find(x=>x.mac===mac)?.ip;
        if(status.config.repeaters[mac]&&status.config.repeaters[mac]!==ip)continue;
        device.ip=ip;
        let group={children:[],uncertain:0};
        if(mac===parent&&direct&&scenario!=='offline'){
          group=structuredClone(example);
          if(roam)group.children.pop();
          if(scenario==='empty')group.children=[];
          group.at=now()-(now()-start)%15;
          for(const [i,c] of group.children.entries())c.rssi+=Math.round(4*Math.sin(group.at/15+i));
          radio.direct++;
        }else{
          if(mac===parent)group.children=[{...example.children[0],rssi:null,stale:true}];
          if(status.repeater_api[mac])Object.assign(group,{source:'estimate',error:'timeout'});
        }
        group.count=group.children.length;
        device.repeater=group;radio.repeaters++;radio.downstream+=group.count;
      }
    }
  }
  let inventory='ready';
  window.addEventListener('DOMContentLoaded',()=>{
    const label=document.createElement('label'),select=document.createElement('select');
    label.textContent=t('Demo · Repeater','Demo · Ripetitore');select.id='demoRepeater';
    for(const [value,title] of [['live',t('Live list','Lista diretta')],['empty',t('Empty list','Lista vuota')],
      ['offline',t('API offline','API non disponibile')],['roam',t('Roaming to router','Roaming verso il router')]]){
      select.add(new Option(title,value));
    }
    select.onchange=()=>{
      scenario=select.value;refreshRepeaters();window.dispatchEvent(new Event('pdw:refresh'));
    };
    label.append(select);
    const wifi=document.createElement('label'),mode=document.createElement('select');
    wifi.textContent=t('Demo · 2.4 GHz','Demo · 2,4 GHz');
    mode.id='demoInventory';
    for(const [key,title] of [['ready',t('Complete','Completo')],
      ['auth',t('Client authenticating','Client in autenticazione')],
      ['missing',t('Incomplete inventory','Inventario incompleto')]]){
      mode.add(new Option(title,key));
    }
    mode.onchange=()=>{
      inventory=mode.value;
      window.dispatchEvent(new Event('pdw:refresh'));
    };
    wifi.append(mode);
    document.getElementById('wifiWatch').prepend(label,wifi);
  });
  // Only network diagnostics follow this scenario. The other demo panels stay live.
  let standby='ready';
  window.addEventListener('load',()=>{
    const form=document.createElement('div'),label=document.createElement('label');
    const select=document.createElement('select'),note=document.createElement('small');
    form.className='pdw-path-form';
    label.textContent=t('Demo · Network diagnostics','Demo · Diagnostica di rete');
    select.id='demoStandby';
    for(const [value,title] of [
      ['unavailable',t('Before reboot','Prima del riavvio')],
      ['ready',t('Main radios online','Radio principali attive')],
      ['active',t('Both radios down','Entrambe le radio guaste')],
      ['draining',t('Main radios restored','Radio principali ripristinate')]
    ])select.add(new Option(title,value));
    select.value=standby;
    select.onchange=()=>{
      standby=select.value;
      window.dispatchEvent(new Event('pdw:refresh'));
    };
    note.textContent=t('wlan0 and wlan1 serve the main networks. The onboard wlan3 uses the same 2.4 GHz SSID and waits for the last client to leave before switching off.',
      'Le radio principali sono wlan0 e wlan1. La riserva integrata wlan3 usa lo stesso SSID a 2,4 GHz e si spegne quando si scollega l’ultimo client.');
    label.append(select);form.append(label,note);
    document.querySelector('#pdw-router .pdw-findings').before(form);

    // Simulate what the modem sees. No address or connection is read.
    const ssh=document.createElement('label'),path=document.createElement('select');
    const result=document.createElement('small');
    ssh.textContent=t('Demo · SSH to Pi Modem','Demo · SSH verso Pi Modem');
    path.id='demoSSH';
    for(const [key,title] of [['nat',t('Standard NAT','NAT ordinario')],
      ['lan1',t('Direct LAN 1','LAN 1 diretta')],['lan2',t('Direct LAN 2','LAN 2 diretta')],
      ['vpn','NetBird'],['mixed',t('LAN and VPN','LAN e VPN')]])path.add(new Option(title,key));
    result.setAttribute('role','status');
    path.onchange=()=>{
      const local=path.value.startsWith('lan');
      const source=local?(path.value==='lan1'?'10.21.0.5':'10.22.0.5'):
        path.value==='mixed'?'10.21.0.5 + 10.80.0.2':'10.80.0.2';
      result.textContent=t('Source seen by Pi Modem','Origine vista da Pi Modem')+' · '+source+' · '+
        (local?t('A running test continues.','Una misura in corso prosegue.'):
          t('A remote or unidentified session stops the test.','Una sessione remota o non identificata ferma la misura.'))+
        t(' New tests and band changes wait.',' Nuove prove e cambi di banda attendono.');
    };
    path.onchange();
    ssh.append(path);
    label.after(ssh);
    form.append(result);
  });
  const local={demo:true,ready:true,revision:'demo',copies:[],config:{profile:'behind-modem',interval:'60',
    probes:'192.0.2.10,192.0.2.11',lookup:'example.org',modem:'80/api/router-link',backup:'',block:'',services:'',forwards:'',https:'0',admin:'',tls_only:'no',failover:'no'}};
  const snapshots=new Map();
  function preview(data){
    const op=data.op;
    if(op==='save'||op==='apply'||op==='restore'){
      const key=Date.now()+'000000.conf';
      snapshots.set(key,{...local.config});
      local.copies=[key,...local.copies].slice(0,5);
    }
    if(op==='apply'||op==='restore'){
      local.candidate=op==='restore'?snapshots.get(data.copy):data.config;
      local.trial='trial';local.until=now()+120;
    }
    if(local.trial&&(now()>=local.until||op==='cancel'||op==='confirm')){
      if(op==='confirm'&&now()<local.until){local.config=local.candidate;local.result='confirmed';}
      else local.result='reverted';
      local.candidate=null;local.trial=null;
    }
    local.seconds=Math.max(0,(local.until||0)-now());
    const probes=Number(local.config.interval)>0 && local.config.probes ? local.config.probes.split(',').length : 0;
    local.diagnostics={at:now(),wan:{total:probes,replies:probes},checks:{wifi:true,bridge:true,dhcp:true,dns:true,pihole:true,route:true,gateway:true,
      lookup:local.config.lookup?true:null,modem:local.config.modem?true:null,internet:probes?true:null,secondary:null},conntrack:11,rate:42.7,latency:probes?24:null,extra:probes?3:null,gateway_ms:0.6,
      link:{at:now(),snr:9,rtt:28,idle:24,quality:'normal',online:true},cpu_wait:12.8,router_cpu_wait:0.4,weight:313,
      hourly:Array.from({length:48},(_,i)=>({at:(Math.floor(now()/3600)-Math.floor(i/2))*3600,
        iface:'wlan'+(i%2),freq:i%2?5180:2437,busy:i%2?14+i%9:i===6?81:47+i%11,
        crowded:i===6,count:i%2?5:12,latency:i%2?1.8:4.1,samples:12})),
      channels:{wlan0:{busy:47,freq:2437},wlan1:{busy:14,freq:5180}}};
    local.diagnostics.checks.ethernet=true;
    local.standby={at:now(),phase:standby,iface:'wlan3',channel:6,
      clients:standby==='active'?3:standby==='draining'?1:null};
    if(standby==='unavailable')local.diagnostics.cpu_wait=local.diagnostics.router_cpu_wait=null;
    if(standby==='active'){
      local.diagnostics.checks.wifi=false;
      local.diagnostics.issues=['wifi'];
      local.diagnostics.channels={};
    }
    return response(local);
  }
  for(const p of Object.values(info.known)){
    const d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());
    p.usage={[d.toISOString().slice(0,10)]:[78000000,352000000]};
  }
  function wifi(url,data){
    if(url.searchParams.get('view')==='router'||data.action==='router')return preview(data);

    refreshRepeaters();
    status.at=info.at=now();
    if(data.action==='alias'||data.action==='retention'){
      if(data.action==='alias' && rows.some(c=>c.mac===data.mac)){
        if(data.alias)info.aliases[data.mac]=String(data.alias).slice(0,48);
        else delete info.aliases[data.mac];
      } else if(data.action==='retention') {
        info.days=data.days;
        if(!data.days){info.events=[];info.known={};}
      }
      return response({saved:true,aliases:info.aliases,days:info.days});
    }
    if(url.searchParams.get('view')==='insights')return response(info);
    if(data.action==='repeaters'){
      status.config.repeaters=data.repeaters;
      status.repeater_api=data.api||{};
      refreshRepeaters();
      window.dispatchEvent(new Event('pdw:refresh'));
      return response({saved:true});
    }
    if(data.action==='settings'){
      status.config={...status.config,...data.config};
      return response({saved:true});
    }
    for (const r of Object.values(status.radios)){
      if(r.at+status.config.interval<=now() && status.config.mode!=='off')r.at=now();
      if(r.inhibit==='cooldown'){
        r.cooldown=Math.max(0,r.last_recovery+status.config.cooldown-r.at);
        if(now()>=r.last_recovery+status.config.cooldown)Object.assign(r,{phase:'HEALTHY',inhibit:'',cooldown:0});
      }
    }
    const radio=status.radios[data.iface];
    if(radio && ['check','recover'].includes(data.action)){
      radio.at=now();
      radio.manual=true;
      const id=String(Date.now());
      status.last_request={id,result:'checked'};
      log('watchdog  '+radio.iface+'  '+data.action);
      if(data.action==='recover' && data.confirm && !radio.inhibit && status.config.mode==='auto'
          && (radio.iface!==interfaces[0] || inventory==='ready')){
        Object.assign(radio,{phase:'RECOVERING',result:'pending',last_reason:'manual',total:radio.total+1});
        setTimeout(()=>{
          Object.assign(radio,{phase:'COOLDOWN',at:now(),last_recovery:now(),inhibit:'cooldown',cooldown:status.config.cooldown,result:'restored'});
          status.history.unshift({at:now(),iface:radio.iface,reason:'manual',result:'restored',duration:3,returned:radio.reachable});
          log('watchdog  '+radio.iface+'  '+radio.reachable+' ARP OK');
        },3000);
      }
      return response({id});
    }
    const low=interfaces[0],r=status.radios[low];
    if(inventory!=='ready' && !r.inhibit && status.config.mode!=='off'){
      const partial={...r,associated:r.associated+1,complete:false};
      if(inventory==='auth')Object.assign(partial,{pending_auth:1,inhibit:'authenticating'});
      else Object.assign(partial,{phase:'UNKNOWN',reason:'inventory',incomplete_checks:2});
      return response({...status,radios:{...status.radios,[low]:partial}});
    }
    return response(status);
  }
  window.fetch = async (input,opts={})=>{
    const url=new URL(input,location.href);
    const data=opts.body?.startsWith('{')?JSON.parse(opts.body):Object.fromEntries(new URLSearchParams(opts.body));
    switch(url.pathname) {
      case '/cgi-bin/stats.sh':return refreshStats();
      case '/cgi-bin/wifi.sh':return wifi(url,data);
      case '/cgi-bin/wps.sh':{
        if(data.action)pairedUntil=data.action==='start'?now()+120:0;
        const active=pairedUntil>now();
        return response({success:true,message:active?'Demo · WPS ON':'Demo · WPS OFF',
          interfaces:Object.fromEntries(interfaces.map(n=>[n,{ready:true,state:active?'active':'idle',remaining_seconds:Math.max(0,pairedUntil-now())}]))});
      }
      case '/cgi-bin/hostapd_ctl.sh':{
        const entry=controls[data.iface];
        if(entry){
          if(data.action==='add_deny'){
            if(!/^([0-9a-f]{2}:){5}[0-9a-f]{2}$/i.test(data.mac))return response({success:false,error:t('Invalid MAC','MAC non valido')});
            entry.deny_list=[...new Set([...entry.deny_list,data.mac])];
          }
          if(data.action==='remove_deny')entry.deny_list=entry.deny_list.filter(m=>m!==data.mac);
          if(['enable_deny','disable_deny'].includes(data.action))entry.deny_enabled=data.action==='enable_deny';
        }
        return response({interfaces:controls,success:true,message:t('Demo updated','Demo aggiornata')});
      }
      case '/cgi-bin/pihole.sh':return response({status:'enabled',dns_queries_today:16480+now()-start,ads_blocked_today:3280,
        ads_percentage_today:328000/(16480+now()-start),domains_being_blocked:188452,top_ads:{'ads.example.net':916,'metrics.example.org':527,'tracker.example.com':231}});
      case '/cgi-bin/readlog.sh':return new Response(history.join('\n'));
      default:throw Error('Unsupported demo request');
    }
  };
  window.seedGraphs = graphs=>{
    const series=[['wlan0 RX','wlan0 TX','wlan1 RX','wlan1 TX'],['CPU','RAM'],[t('System','Sistema'),'wlan0','wlan1']];
    const means=[[161,656,3100,9200],[13,31],[48,49,52]];
    const colors=[['#087fa1','#087fa1','#9b5ce5','#9b5ce5'],['#087fa1','#9b5ce5'],['#de6c45','#087fa1','#9b5ce5']];
    graphs.forEach((ch,i)=>{
      series[i].forEach((label,j)=>chartSeries(ch,label,colors[i][j],label.endsWith('TX')));
      for(let k=300;k>0;k--){
        const values=series[i].map((label,j)=>[label,round(means[i][j]*(i===2||label==='RAM'?1+(wave(5*j-k)-1)*.04:wave(j*4-k)))]);
        chartAppend(ch,Object.fromEntries(values),Date.now()-k*3000);
      }
    });
  };
})();
