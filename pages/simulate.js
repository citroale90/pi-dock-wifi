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
  function wifi(url,data){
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
      for(const radio of Object.values(status.radios)){
        radio.repeaters=radio.downstream=0;
        for(const mac of radio.clients){
          const sample=info.devices[mac];
          if(sample.repeater&&!sample.demoGroup)sample.demoGroup=sample.repeater;
          delete sample.repeater;
          if(!Object.hasOwn(data.repeaters,mac))continue;
          const ip=stats.clients[radio.iface].find(x=>x.mac===mac)?.ip;
          if(data.repeaters[mac]&&data.repeaters[mac]!==ip)continue;
          sample.ip=ip;
          sample.repeater=sample.demoGroup||{children:[],count:0,uncertain:0};
          radio.repeaters++;radio.downstream+=sample.repeater.count;
        }
      }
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
      if(data.action==='recover' && data.confirm && !radio.inhibit && status.config.mode==='auto'){
        Object.assign(radio,{phase:'RECOVERING',result:'pending',last_reason:'manual',total:radio.total+1});
        setTimeout(()=>{
          Object.assign(radio,{phase:'COOLDOWN',at:now(),last_recovery:now(),inhibit:'cooldown',cooldown:status.config.cooldown,result:'restored'});
          status.history.unshift({at:now(),iface:radio.iface,reason:'manual',result:'restored',duration:3,returned:radio.reachable});
          log('watchdog  '+radio.iface+'  '+radio.reachable+' ARP OK');
        },3000);
      }
      return response({id});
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
