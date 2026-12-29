/* Generate README screenshots from the actual public UI. No router or credentials.
 * Run with Node, Playwright and Chrome on the development machine only. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..');
const target = path.resolve(process.argv[2] || path.join(root, 'docs/assets'));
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
    const names = i?['notebook','tablet','media-player','storage']:['sensor','speaker','printer'];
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

async function capture(browser,lang) {
  const it=lang==='it', {stats,info,status}=demo(it);
  const page=await browser.newPage({viewport:{width:1280,height:1100},serviceWorkers:'block',
    timezoneId:'UTC',locale:it?'it-IT':'en-GB',deviceScaleFactor:1.5});
  const errors=[];
  page.setDefaultTimeout(5000);
  page.on('pageerror',err=>errors.push(err.message));
  await page.clock.setFixedTime(at*1000);
  await page.addInitScript(()=>{
    if (window.top!==window || location.origin!=="https://demo.invalid") return;
    localStorage.setItem('pdw.categories.1',JSON.stringify(['overview','stations','ap','hardware']));
  });
  const html=body=>({contentType:'text/html; charset=utf-8',body});
  await page.route('**/*',route=>{
    const req=route.request(),u=new URL(req.url()),p=u.pathname;
    if (u.origin!==origin || req.method()!=='GET') return route.abort();
    if (p==='/') return route.fulfill(html(it?embedded('index.html'):read('i18n/en/index.html')));
    if (p==='/login.html') return route.fulfill(html(it?embedded('login.html','END_DASHBOARD_LOGIN'):read('i18n/en/login.html')));
    if (/^\/(wifi-watch|router-live|insights|language)\.(js|css)$/.test(p))
      return route.fulfill({path:path.join(root,'config/wifi',p.slice(1))});
    if (p==='/cgi-bin/fastfetch.sh') return route.fulfill(html(hardware(it)));
    if (p==='/cgi-bin/stats.sh') return route.fulfill({json:stats});
    if (p==='/cgi-bin/wifi.sh') return route.fulfill({json:u.searchParams.get('view')==='insights'?info:status});
    return route.abort();
  });
  const file=(key,ext='png')=>path.join(target,'admin-'+key+(it?'':'-en')+'.'+ext);
  const shot={animations:'disabled',caret:'hide'};
  await page.goto(origin+'/');
  await page.locator('.pdw-radios svg').first().waitFor();
  await page.locator('#wifiWatch article').first().waitFor();
  await page.locator('.pdw-name').first().waitFor();
  assert.equal(await page.locator('.pdw-name').count(),7);
  const section=key=>page.locator('[data-category="'+key+'"]');
  async function overview(width,key,ext) {
    await page.setViewportSize({width,height:1450});
    await page.evaluate(()=>window.scrollTo(0,0));
    const box=await section('overview').boundingBox();
    const height=Math.ceil(box.y+box.height)+18;
    await page.waitForTimeout(500);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.screenshot({...shot,clip:{x:0,y:0,width,height},path:file(key,ext),...(ext==='jpg'?{quality:96}:{})});
  }
  await overview(1280,'dashboard','jpg');
  await overview(390,'mobile','png');
  await page.setViewportSize({width:1200,height:1460});
  await page.locator('.theme-toggle').first().click();
  await page.waitForFunction(()=>document.documentElement.dataset.theme==='dark');
  const focus=async (loc,key)=>{
    await loc.evaluate(e=>e.scrollIntoView({block:'center',behavior:'instant'}));
    await page.waitForTimeout(430);
    const {x,y,width,height}=await loc.boundingBox();
    assert.ok(x>=10 && y>=12 && y+height<=1448);
    await page.screenshot({...shot,path:file(key),clip:{x:x-10,y:y-(key==="system"?0:10),width:width+20,height:height+(key==="system"?0:20)}});
  };
  await focus(page.locator('#wifiWatch'),'watchdog');
  await page.frameLocator('#fastfetchIframe').locator('.logo').waitFor();
  await focus(section('hardware'),'system');
  await page.locator('.pdw-name').first().click();
  await page.locator('.pdw-expanded svg').first().waitFor();
  await focus(section('stations'),'clients');
  await page.setViewportSize({width:820,height:760});
  await page.goto(origin+'/login.html');
  await page.locator('input[type=password]').first().waitFor();
  assert.equal(await page.locator('input[type=password]').first().inputValue(),'');
  await page.screenshot({...shot,path:file('login','jpg'),quality:96});
  assert.deepEqual(errors,[]);
  console.log(lang,'OK');
  await page.close();
}

(async()=>{
  fs.mkdirSync(target,{recursive:true});
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  try { for(const lang of ['it','en']) await capture(browser,lang); }
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
