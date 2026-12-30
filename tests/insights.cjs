/* Synthetic, fully intercepted fixtures. Optional WIFI_LAB_HTML for the local edition. */
const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict');
const path=require('path');
process.chdir(path.join(__dirname,'..'));
const it=fs.readFileSync('Dockerfile','utf8').split("tee /var/www/status/index.html > /dev/null <<'END_SCRIPT'\n")[1].split('\nEND_SCRIPT')[0];
const cases=process.env.WIFI_LAB_HTML?[['router',fs.readFileSync(process.env.WIFI_LAB_HTML,'utf8')]]:[['it',it],['en',fs.readFileSync('i18n/en/index.html','utf8')]];
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{
 for(const [lang,html] of cases){
 const p=await browser.newPage({viewport:{width:1024,height:970},hasTouch:true});p.setDefaultTimeout(4500);
 const mac='02:00:00:00:cc:01',hostname='archivio',iface='study',ip='192.0.2.10',at=Math.floor(Date.now()/1000);
 const errors=[],posts=[],ranges=[];
 const sample={rx:4.7,tx:32.1,freq:5180,count:1,busy:15,temperature:52.4,noise:-93,latency:1.55,at,hostname,mac,ip};
 const series=Array.from({length:10},(_,i)=>({...sample,busy:18+Math.sin(i)*6,at:at-(9-i)*30}));
 const d={aliases:{},days:7,radios:{study:sample,desk:{...sample,freq:2437}},series:{study:series,desk:series},
   events:[{kind:'roam',severity:'info',iface,mac,origin:'desk',at},{kind:'DEGRADED',severity:'warning',iface:'desk',reason:'arp_pattern',at}],
   devices:{[mac]:{ip,repeater:{count:1,uncertain:1,children:[{ip:'192.0.2.49',mac:'02:00:00:00:ee:01',hostname:'readinglamp<img>',stale:true}]},status:'active',iface,age:5567,retries:23,failed:1,standard:'802.11ax',power:false,rx_phy:260,tx_phy:390,last_arp:at}},
   known:{[mac]:{iface,hostname,seen:at,signal:[[at-30,-61],[at,-51]]}},at};
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',async r=>{
  const u=new URL(r.request().url()),a=u.pathname;
  if(u.hostname!=='test.invalid')return r.abort();
  if(a==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:html});
  if(/^\/(wifi-watch|router-live|insights|language)\.(js|css)$/.test(a))return r.fulfill({path:path.resolve('config/wifi/'+a.slice(1))});
  if(a==='/cgi-bin/stats.sh'){
   const rows=[{mac,hostname,ip,rssi:-51,hostname_source:'reservation',ip_source:'reservation',rx_live:9.6,tx_live:52.1}];
   return r.fulfill({json:{uptime:'2h',cpu:12,temp:50,ram:25,wifi:{study:{rx:20,tx:32,info:{client_count:1,ssid:'Lab'},temp:53,hostapd:{channel:36,width:80}}},clients:{study:rows}}});
  }
  if(a==='/cgi-bin/wifi.sh'){
   if(r.request().method()==='POST'){
     assert.equal(r.request().headers()['x-dashboard-request'],'1');
     const m=r.request().postDataJSON();posts.push(m);
     if(m.action==='alias'){
       assert.equal(m.previous,d.aliases[mac]||'');assert.equal(m.mac,mac);
       if(m.alias)d.aliases[mac]=m.alias;else delete d.aliases[mac];
     }else if(m.action==='retention')d.days=m.days;
     else throw Error('unexpected operation');
     return r.fulfill({json:{aliases:d.aliases,days:d.days,saved:true}});
   }
   if(u.searchParams.has('view')){ranges.push(u.searchParams.get('window'));return r.fulfill({json:d});}
   return r.fulfill({json:{config:{mode:'auto',failures:3,minimum:2},radios:{study:{iface,state:'ENABLED',phase:'DEGRADED',reason:'arp_pattern',at,streak:2,pairs:4,associated:3,reachable:0,verifiable:2,inhibit:'startup'}},grace_left:60,at,history:[]}});
  }
  return r.abort();
 });
 await p.goto('https://test.invalid/');
 const one=s=>p.locator(s).first(),btn=one('.pdw-name'),modal=one('.pdw-edit'),panel=one('.pdw-insights'),extra=one('.pdw-expanded');
 await one('.pdw-radios svg').waitFor();
 await one('.ww-timer').waitFor();assert.match(await one('.ww-card').innerText(),/2 \/ 3/);
 // Reflow after loading the two radio panels can move the target under the header.
 async function tap(locator){
   await locator.evaluate(e=>e.scrollIntoView({block:'center',behavior:'instant'}));
   await p.waitForTimeout(330);await locator.click();
 }
 await tap(btn);
 await extra.waitFor();assert.match(await extra.innerText(),/802.11ax/);assert.match(await extra.innerText(),/dnsmasq/);
 assert.match(await one('.pdw-proxy').innerText(),/1 client/);
 assert.match(await one('.pdw-downstream').innerText(),/readinglamp<img>/);
 assert.equal(await p.locator('.pdw-downstream img').count(),0);
 await one('.pdw-expanded button').click();
 const input=modal.locator('input');
 const alias='Casa <img src=x onerror=alert()> con nome lungo';
 await input.fill(alias);await p.waitForTimeout(1400);assert.equal(await input.inputValue(),alias);
 await modal.locator('button.primary').click();await p.waitForFunction(a=>document.querySelector('.pdw-name')?.textContent===a,alias);
 assert.equal(await btn.locator('img').count(),0);
 for(const q of ['Casa','archivio','readinglamp','192.0.2.49','ee:01']){
    await one('#searchInput').fill(q);assert.equal(await p.locator('.pdw-name').count(),1);
 }
 await one('#searchInput').fill('');
 const known=one('[data-category="stations"] details.pdw-history');
 const ev=one('[data-category="log"] details.pdw-history');
 await known.locator('summary').click();await ev.locator('summary').click();
 await ev.locator('select').nth(2).selectOption('warning');
 assert.equal(await ev.locator('.pdw-logrow').count(),1);
 await ev.locator('select').nth(2).selectOption('');await ev.locator('input').fill('Casa');
 assert.match(await ev.locator('.pdw-scroll').innerText(),/Roaming/);
 await known.locator('button.btn-sm').click();await input.fill('14');await modal.locator('.primary').click();
 await modal.waitFor({state:'hidden'});assert.equal(d.days,14);
 await panel.locator('select').nth(1).selectOption('86400');await one('.pdw-radios svg').waitFor();
 const dl=p.waitForEvent('download');await panel.locator('button').first().click();
 const exported=fs.readFileSync(await (await dl).path(),'utf8');
 for(const sensitive of [mac,ip,hostname,'readinglamp','192.0.2.49','ee:01','Casa','study','desk',String(at)])assert.ok(!exported.includes(sensitive));
 assert.equal(JSON.parse(exported).windowSeconds,86400);
 assert.ok(ranges.includes('86400'));
 for(const width of [320,360,390,663,720,768,820,1024,1440]){
   await p.setViewportSize({width,height:940});
   const issues=await p.evaluate(()=>[...document.querySelectorAll('.pdw-tools,.pdw-expanded,.pdw-history,.pdw-stats,.pdw-insights,.pdw-radios article,.pdw-name,#clientTables,#clientTables td,.pdw-controls')].filter(e=>e.scrollWidth>e.clientWidth+2||e.getBoundingClientRect().right>innerWidth+1).map(e=>[e.className,e.clientWidth,e.scrollWidth]));
   assert.deepEqual(issues,[],width+'px');
   if(process.env.WIFI_SHOTS&&[390,1024].includes(width)){
     await p.locator('#themeToggle').click();await p.waitForTimeout(300);
     await p.locator('.pdw-name').first().evaluate(e=>e.textContent='Archivio locale');
    await one('[data-category="overview"]').screenshot({path:process.env.WIFI_SHOTS+'/'+lang+width+'.png'});
     await one('#clientTables').screenshot({path:process.env.WIFI_SHOTS+'/'+lang+'-detail'+width+'.png'});
   }
 }
 await tap(one('[data-category="stations"] .pdw-fold'));
 await one('.pdw-tools button').click();
 await one('.pdw-order [data-key="terminal"] input').uncheck();
 await one('.pdw-actions .primary').click();await p.reload();
 await one('.pdw-radios svg').waitFor();assert.equal(await panel.locator('select').nth(1).inputValue(),'86400');
 assert.ok(await one('[data-category="terminal"]').isHidden());assert.ok(await one('#clientTables').isHidden());
 await tap(one('[data-category="stations"] .pdw-fold'));
 await tap(btn);await one('.pdw-expanded button').click();await input.fill('');await modal.locator('.primary').click();
 await p.waitForFunction(h=>document.querySelector('.pdw-name')?.textContent===h,hostname);
 assert.deepEqual(posts.map(m=>m.action),['alias','retention','alias']);assert.deepEqual(errors,[]);
 console.log(lang,'OK · aliases, live details, retention, filters, charts, anonymized export, layout persistence, 9 widths');await p.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1;});
