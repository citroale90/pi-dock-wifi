/* Generate README screenshots from the actual public UI. No router or credentials.
 * Run with Node, Playwright and Chrome on the development machine only. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..');
const target = path.resolve(process.argv[2] || path.join(root, 'docs/assets'));
const { read, embedded, hardware, demo, at, origin } = require('../pages/sample.cjs');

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
