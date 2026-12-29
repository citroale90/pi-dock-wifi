/* Synthetic browser session. All network requests are intercepted. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const root = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(root, file), 'utf8');
const docker = read('Dockerfile');
const pages = {};
for (const file of ['index.html','login.html']) {
  const end = file === 'index.html' ? 'END_SCRIPT' : 'END_DASHBOARD_LOGIN';
  const it = docker.split("tee /var/www/status/"+file+" > /dev/null <<'"+end+"'\n")[1].split('\n'+end)[0];
  pages[file] = {it, en: read('i18n/en/'+file)};
}

const origin = 'https://demo.invalid';
async function test(browser, server) {
  const other = server === 'it' ? 'en' : 'it';
  const context = await browser.newContext({serviceWorkers:'block', timezoneId:'UTC', viewport:{width:390,height:850}});
  const page = await context.newPage();
  const errors = [], writes = [];
  const cookie = async () => (await context.cookies(origin)).find(c=>c.name === 'pdw_language');
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(5500);
  await page.clock.setFixedTime(new Date('2026-01-01T10:00:00Z'));
  await context.route('**/*',async r=>{
    const req=r.request(),u=new URL(req.url()),p=u.pathname;
    if (u.origin!==origin) return r.abort();
    if (req.method()!=='GET') { writes.push(p);return r.abort(); }
    const file = p==='/'?'index.html':p.slice(1);
    if (Object.hasOwn(pages,file)) {
      const language=(await cookie())?.value;
      const locale=['it','en'].includes(language)?language:server;
      return r.fulfill({contentType:'text/html; charset=utf-8',body:pages[file][locale]});
    }
    if (/^\/(wifi-watch|router-live|insights|language)\.(js|css)$/.test(p))
      return r.fulfill({path:path.join(root,'config/wifi',file)});
    return r.abort();
  });
  const control=page.locator('#languageSelect');
  async function check(lang,preference) {
    await control.waitFor();
    assert.equal(await page.locator('html').getAttribute('lang'),lang);
    assert.equal(await control.inputValue(),preference);
    if (new URL(page.url()).pathname === '/')
      assert.match(await page.locator('#headerClock').textContent(),lang==='it'?/^Gio /:/^Thu /);
    assert.ok((await page.locator('.pdw-language span').textContent()).includes(lang.toUpperCase()));
    assert.equal(await control.locator('option').count(),3);
    assert.equal(await control.getAttribute('aria-label'),lang==='it'?'Lingua della pagina':'Page language');
  }
  async function switchTo(value) {
    await Promise.all([page.waitForEvent('load'), control.selectOption(value)]);
    await check(value||server,value);
  }
  async function layout() {
    for (const width of [320,360,375,381,390,430,480,501,641,768,1024,1440]) {
      await page.setViewportSize({width,height:820});
      const fits=await page.evaluate(()=>{
        const head=document.querySelector('.header');
        const rects=[...head.querySelectorAll('.brand,.header-title,.pdw-language,#themeToggle,.header-right .btn-sm,.notif-btn,#headerClock,.theme-label')]
          .map(n=>n.getBoundingClientRect()).filter(r=>r.width).sort((a,b)=>a.x-b.x);
        return head.scrollWidth<=innerWidth+1 && rects.every((r,i)=>r.x>=0&&r.right<=innerWidth+1&&(!i||r.x>=rects[i-1].right-1));
      });
      assert.ok(fits,'header bounds: '+page.url()+' '+width+'px '+server);
    }
  }
  try {
    await page.goto(origin+'/login.html');
    await check(server,'');
    await layout();
    await page.locator('#themeToggle').click();
    await switchTo(other);
    assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
    const saved=await cookie();
    assert.equal(saved.secure,true);
    assert.equal(saved.sameSite,'Lax');
    assert.equal(saved.path,'/');
    assert.ok(saved.expires>Date.now()/1000);
    await page.goto(origin+'/');
    await check(other,other);
    await layout();
    await page.locator('#themeToggle').click();
    await switchTo(server);
    assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
    await switchTo('');
    assert.equal(await cookie(),undefined);
    await control.selectOption(server);
    await check(server,server);
    await page.reload();
    await check(server,server);
    await page.locator('#customIframe').evaluate(f=>f.setAttribute('src','/terminal/'));
    page.once('dialog',d=>d.dismiss());
    await control.selectOption(other);
    await check(server,server);
    assert.equal((await cookie()).value,server);
    page.once('dialog',d=>d.accept());
    await switchTo(other);
    await switchTo('');
    assert.equal(await cookie(),undefined);
    await context.addCookies([{url:origin,name:'pdw_language',value:'unknown'}]);
    await page.goto(origin+'/login.html');
    await check(server,'');
    assert.deepEqual(errors,[]);
    assert.deepEqual(writes,[]);
    console.log(server,'OK · login, dashboard, 12 widths, preference, reset, theme, terminal guard, no writes');
  } finally { await context.close(); }
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  try {for(const server of ['it','en']) await test(browser,server);}
  finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
