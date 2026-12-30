/* Run against both shipped dashboards. Synthetic data, no network passthrough. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');
const dock=read('Dockerfile');
const it=dock.split("tee /var/www/status/index.html > /dev/null <<'END_SCRIPT'\n")[1].split('\nEND_SCRIPT')[0];
const time=Math.floor(Date.now()/1000);
const radio={iface:'garden',freq:2412,phase:'HEALTHY',state:'ENABLED',up:true,forward:true,
  reason:'responses',bridge:'inside',at:time,associated:7,verifiable:6,reachable:5,arp:4,nd:1,
  total:0,cooldown:0,clients:['02:aa:00:00:00:01','02:aa:00:00:00:02'],inhibit:''};
const data={config:{mode:'auto',interval:30,minimum:2,failures:3,grace:120,cooldown:900,hourly:2,
  references:[],log_kib:512,backups:3},history:[{iface:'office',at:time-2000,duration:20,returned:2,
  result:'restored',reason:'arp_pattern'}],radios:{garden:{...radio,
  phase:'SUSPECT',reason:'reference',ambiguous:1,missing_references:[radio.clients[0]],
  last_anomaly:time-3,last_anomaly_reason:'inventory'},office:{...radio,iface:'office',freq:5180,
  phase:'DEGRADED',reason:'arp_pattern',associated:5,verifiable:2,reachable:0,arp:0,nd:0,
  last_anomaly:time-3,last_recovery:time-2000,total:1,last_reason:'arp_pattern',result:'restored'}}};
(async()=>{
for(const r of Object.values(data.radios)){r.complete=true;r.ipv4=r.verifiable;}
const browser=await chromium.launch({channel:process.env.CHROME_CHANNEL||'chrome',headless:true,
  args:['--disable-background-networking']});
try {
for(const [lang,html] of [['it',it],['en',read('i18n/en/index.html')]]){
  const page=await browser.newPage({viewport:{width:1024,height:970},hasTouch:true});
  const errors=[],posts=[];
  page.on('pageerror',err=>errors.push(err.message));
  // Keep the real page, including its legacy scripts. No network passthrough.
  const source=html;
  await page.route('**/*',async r=>{
    const url=new URL(r.request().url()),p=url.pathname;
    if(url.hostname==='cdn.jsdelivr.net' && p==='/npm/chart.js')
      return r.fulfill({contentType:'application/javascript',body:'window.Chart=class{constructor(el,c){Object.assign(this,c)}update(){}resize(){}}'});
    if(url.hostname!=='test.invalid')return r.abort();
    if(p==='/')return r.fulfill({contentType:'text/html; charset=utf-8',body:source});
    if(['/language.js','/language.css','/wifi-watch.js','/wifi-watch.css','/router-live.js','/router-live.css','/insights.js','/insights.css'].includes(p))
      return r.fulfill({path:path.join(root,'config/wifi',p)});
    if(p!=='/cgi-bin/wifi.sh')return r.abort();
    if(r.request().method()==='POST'){
      assert.equal(r.request().headers()['x-dashboard-request'],'1');
      posts.push(r.request().postDataJSON());
      return r.fulfill({json:{id:'test'}});
    }
    return r.fulfill({json:data});
  });
  await page.goto('https://test.invalid/');
  const ui=page.locator('#wifiWatch');
  await ui.locator('article').first().waitFor({timeout:4000});
  assert.equal(await ui.locator('article').count(),2);
  const card=await ui.locator('article').first().innerText();
  for(const label of [radio.clients[0], ...(lang==='it'
    ? ['IPv4 ambigui esclusi','Associazioni incomplete','Riferimenti senza risposta']
    : ['Ambiguous IPv4 excluded','Incomplete associations','Unanswered references'])]){
    assert.ok(card.toLowerCase().includes(label.toLowerCase()),label);
  }
  for(const width of [320,390,663,768,1024,1440]){
    await page.setViewportSize({width,height:970});
    for(const theme of ['light','dark']){
      await page.evaluate(t=>document.documentElement.dataset.theme=t,theme);
      const issues=await ui.evaluate(root=>[root,...root.querySelectorAll('article,dl,dd,button,.ww-metrics,span')].filter(e=>e.clientWidth>0&&e.scrollWidth-e.clientWidth>1).map(e=>e.tagName));
      assert.deepEqual(issues,[],lang+' '+theme+' '+width);
      if(process.env.SHOTS&&lang==='it'&&[390,1024].includes(width))
        await ui.screenshot({path:path.join(process.env.SHOTS,theme+width+'.png'),style:'.header{position:static!important}*{transition:none!important}'});
    }
  }
  await page.setViewportSize({width:360,height:720});
  const cycle=ui.locator('article').last().locator('button').last();
  await cycle.click();
  const dialog=ui.locator('dialog[open]');
  assert.match(await dialog.innerText(),/02:aa:00:00:00:02/);
  await dialog.locator('button').first().click();
  assert.equal(posts.length,0);
  await cycle.click();
  await dialog.locator('button').last().click();
  await dialog.waitFor({state:'hidden',timeout:2000});
  assert.equal(posts[0].confirm,true);
  assert.equal(posts[0].iface,'office');
  await ui.locator('article').first().locator('button').first().click();
  await page.waitForTimeout(100);
  assert.equal(posts[1].action,'check');
  await ui.locator('.ww-bar button').first().click();
  assert.ok(await dialog.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await dialog.locator('select').selectOption('observe');
  await dialog.locator('input[name=interval]').fill('45');
  await dialog.locator('button').last().click();
  await dialog.waitFor({state:'hidden',timeout:2000});
  assert.equal(posts[2].config.interval,45);
  assert.equal(posts[2].config.mode,'observe');
  await ui.locator('.ww-bar button').last().click();
  assert.ok(await dialog.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  const map=dialog.locator('textarea'),apply=dialog.locator('.ww-primary');
  await map.fill('02:00:00:00:AB:01\n02:00:00:00:ab:01');
  await apply.click();assert.equal(posts.length,3);assert.ok(await dialog.isVisible());
  await map.fill('02:00:00:00:AB:01 https://invalid.example/');
  await apply.click();assert.equal(posts.length,3);assert.ok(await dialog.isVisible());
  await map.fill('02:00:00:00:AB:01 /clients\n02:00:00:00:ab:02 192.0.2.14 :8080/api/Stations');
  await apply.click();await dialog.waitFor({state:'hidden',timeout:2000});
  assert.deepEqual(posts[3],{action:'repeaters',previous:{},previous_api:{},api:{'02:00:00:00:ab:01':'/clients','02:00:00:00:ab:02':':8080/api/Stations'},repeaters:{'02:00:00:00:ab:01':'','02:00:00:00:ab:02':'192.0.2.14'}});
  assert.deepEqual(errors,[]);
  console.log(lang,'6 widths × 2 themes, confirm, cancel, check and settings OK');
  await page.close();
}
} finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
