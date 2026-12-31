// Synthetic data shared by the public demo and screenshot tests.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');
const docker = read('Dockerfile');
const embedded = (file, end='END_SCRIPT') => {
  const part = docker.split("tee /var/www/status/"+file+" > /dev/null <<'"+end+"'\n");
  assert.equal(part.length, 2);
  return part[1].split('\n'+end)[0];
};
const at = Date.UTC(2026, 11, 29, 10, 24, 30) / 1000;
const origin = 'https://demo.invalid';
const stations = ['wlan0', 'wlan1'];

function demo(it) {
  const stats = {uptime:'6d 04h 12m',cpu:12.4,ram:31.6,temp:48.2,wifi:{},clients:{}};
  const info = {at,days:7,radios:{},devices:{},series:{},aliases:{},known:{},events:[]};
  const status = {at,config:{mode:'auto',interval:30,minimum:2,failures:3,grace:120,
    cooldown:900,hourly:2,references:[],log_kib:512,backups:3},radios:{},history:[]};
  for (const [i,iface] of stations.entries()) {
    const freq=i?5180:2437;
    const names = i?['notebook','tablet','media-player','storage']:['sensor','speaker','repeater'];
    const signal = i?[-48,-53,-61,-50]:[-55,-62,-58];
    const clients = names.map((hostname,j)=>{
      const id=10+i*10+j;
      const mac='02:00:00:00:00:'+id;
      const ip='192.0.2.'+id;
      const rssi=signal[j];
      const age=5567+id;
      const rx_live=i?6.2:0.43, tx_live=i?18.4:1.75;
      info.devices[mac]={status:'active',iface,age,signal:rssi,standard:'802.11ax',power:false,
        retries:13,failed:0,rx_phy:i?720:144,tx_phy:i?866:172,airtime:8,arp_ms:1.51,last_arp:at};
      info.known[mac]={iface,hostname,seen:at,
        signal:[-3,-2,-2,-1,-3,-5,-3,-4,-1,0,0].map((s,k)=>[at-(10-k)*30,rssi+s])};
      if (!j) {
        info.aliases[mac]=i?(it?'Portatile':'Laptop'):(it?'Sensore studio':'Office sensor');
        if (i) info.events.push({kind:'roam',severity:'info',iface,mac,origin:'wlan0',at:at-5567});
      }
      return {mac,ip,hostname,rssi,age,rx_live,tx_live,ip_confirmed:true,ip_source:'lease',hostname_source:'reservation'};
    });
    const count=clients.length;
    const busy = i?[12,15,33,19,21,30,26,10,14,18,24]:[28,30,25,27,42,38,26,32,31,37,35];
    const point={freq,count,rx:i?24.8:1.29,tx:i?73.6:5.25,temperature:i?52.4:49.6,
      noise:i?-94:-91,latency:i?1.31:2.47};
    info.series[iface]=busy.map((x,k)=>({...point,at:at-(10-k)*30,busy:x}));
    info.radios[iface]=info.series[iface].at(-1);
    stats.clients[iface]=clients;
    stats.wifi[iface]={info:{client_count:count,ssid:'Demo WiFi'},temp:point.temperature,
      rx:point.rx,tx:point.tx,hostapd:{channel:i?36:6,width:i?80:20}};
    status.radios[iface]={iface,at,freq,bridge:'br0',up:true,forward:true,phase:'HEALTHY',state:'ENABLED',reason:'responses',
      associated:count,verifiable:count,reachable:count,arp:count,nd:0,total:0,
      clients:clients.map(c=>c.mac),inhibit:'',complete:true,ipv4:count,cooldown:0};
  }
  info.events.unshift(
    {kind:'HEALTHY',severity:'info',iface:stations[1],reason:'responses',at:at-52},
    {kind:'SUSPECT',severity:'warning',iface:stations[1],reason:'arp_pattern',at:at-82},
    {kind:'join',severity:'info',iface:stations[0],mac:stats.clients[stations[0]][0].mac,at:at-5566}
  );
  const parent=stats.clients[stations[0]][2];
  status.config.repeaters={[parent.mac]:''};
  status.repeater_api={[parent.mac]:'/clients'};
  const children=['lamp','thermostat'].map((hostname,i)=>({
    mac:'02:00:00:00:fd:0'+(i+1),ip:'192.0.2.'+(81+i),hostname,rssi:i?-62:-46
  }));
  Object.assign(info.devices[parent.mac],{ip:parent.ip,repeater:{
    source:'direct',at,count:children.length,children,uncertain:0,
    bridge:{ready:true,forwarding:true,hooks_healthy:true,channel:6,tx_fail:3,reconnects:1,ap_to_sta:1420,sta_to_ap:2155}
  }});
  Object.assign(status.radios[stations[0]],{repeaters:1,direct:1,downstream:children.length});
  return {stats,info,status};
}

// Only the two static HTML blocks are used. Never execute the CGI on a host.
function hardware(it) {
  const script=it?embedded('cgi-bin/fastfetch.sh'):read('i18n/en/cgi-bin/fastfetch.sh');
  const blocks=script.split("cat <<'HTMLEOF'\n").slice(1).map(x=>x.split('\nHTMLEOF')[0]);
  assert.equal(blocks.length,2);
  const fields={OS:'Debian GNU/Linux 13 (arm64)',Host:'Raspberry Pi 5',Kernel:'Linux 6.12',
    CPU:'4 × Cortex-A76',GPU:'VideoCore VII',Memory:'2.53 GiB / 8 GiB',Swap:'0 B / 2 GiB',
    'Disk (/)':'12 GiB / 64 GiB','Local IP':'192.0.2.1/24'};
  const values=Object.entries(fields).map(([k,v])=>'<div class="l">'+k+':</div><div class="v">'+v+'</div>');
  return blocks.join(values.join(''));
}

module.exports = {read, embedded, hardware, demo, at, origin};
