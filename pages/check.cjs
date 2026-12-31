// Serve just the generated files, with the same project subpath as GitHub Pages.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const types = {'.txt':'text/plain','.css':'text/css', '.js':'text/javascript', '.html':'text/html'};
const prefix = '/pi-dock-wifi/';

async function main() {
  const target = process.argv[2];
  const remote = target?.startsWith('https://');
  const files = new Map();
  let server, browser, url;
  try {
    if (remote) {
      url = new URL(target);
    } else {
      for (const name of fs.readdirSync(target)) {
        const mime = types[path.extname(name)];
        assert.ok(mime && !fs.lstatSync(path.join(target,name)).isSymbolicLink(),name);
        files.set(prefix + name, {mime, data:fs.readFileSync(path.join(target,name))});
      }
      server = http.createServer((req,res) => {
        const key = req.url.split('?')[0];
        const file = files.get(key === prefix ? prefix + 'index.html' : key);
        if (!file) return res.writeHead(404).end();
        res.writeHead(200, {'Content-Type':file.mime + '; charset=utf-8'}).end(file.data);
      });
      await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
      url = new URL('http://127.0.0.1:' + server.address().port + prefix);
    }
    browser = await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
    const page = await browser.newPage({locale:'it-IT',reducedMotion:'reduce', serviceWorkers:'block'});
    page.setDefaultTimeout(9000);
    const errors = [];
    let requests = 0;
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if(m.type()==='error') errors.push(m.text().slice(0,160)); });
    page.on('websocket', () => errors.push('WebSocket attempted'));
    page.on('response', r => {if (!r.ok()) errors.push(r.status() + ' ' + new URL(r.url()).pathname);});
    await page.route('**/*', route => {
      const r = route.request(), u = new URL(r.url());
      if (u.origin !== url.origin || !u.pathname.startsWith(url.pathname) ||
          r.method() !== 'GET' || !['script','stylesheet','document'].includes(r.resourceType())) {
        errors.push('Unexpected request ' + u.pathname);
        return route.abort();
      }
      requests++;
      return route.continue();
    });
    try {
      await page.goto(url.href, {timeout:30000});
      for(const lang of ['en','it']){
        await page.locator('html[lang="'+lang+'"] .pdw-name').first().waitFor();
        assert.equal(await page.locator('#languageSelect').inputValue(),lang);
        assert.equal(await page.locator('.pdw-name').count(),7);
        const panel=page.locator('#pdw-router');
        await panel.locator(':scope > summary').click();
        await panel.locator('[data-state=ok]').first().waitFor();
        await panel.locator('details summary').click();
        await page.fill('#pdw-interval','45');
        page.once('dialog', d=>d.accept());
        await panel.getByRole('button',{name:/120 s/}).click();
        await panel.getByRole('button',{name:/^Confirm$|^Conferma$/}).click();
        await page.waitForFunction(()=>document.querySelector('#pdw-interval').value==='45');
        page.once('dialog', d=>d.accept());
        await panel.getByRole('button',{name:/Try backup|Prova copia/}).click();
        await panel.getByRole('button',{name:/^Revert$|^Ripristina$/}).click();
        await page.waitForFunction(()=>document.querySelector('#pdw-interval').value==='45');
        await panel.locator(':scope > summary').click();
        const proxy=page.locator('.pdw-proxy:visible');
        await proxy.waitFor();
        assert.match(await proxy.innerText(),lang==='it'?/Ripetitore · 2 client/:/Repeater · 2 clients/);
        await page.locator('.pdw-name').filter({hasText:'repeater'}).click();
        await page.locator('.pdw-downstream li').last().waitFor();
        assert.equal(await page.locator('.pdw-downstream li').count(),2);
        const group=page.locator('.pdw-downstream');
        assert.match(await group.innerText(),/dBm/);
        assert.match(await group.innerText(),lang==='it'?/Riconnessioni/:/Reconnects/);
        await page.selectOption('#demoRepeater','empty');
        await group.getByText(lang==='it'?'Nessun client associato':'No associated clients').waitFor();
        assert.equal(await group.locator('li').count(),0);
        await page.selectOption('#demoRepeater','offline');
        await group.locator('.pdw-api-note').waitFor();
        assert.match(await group.innerText(),/ARP/);
        await page.selectOption('#demoRepeater','roam');
        await page.locator('.pdw-name').filter({hasText:'thermostat'}).waitFor();
        assert.equal(await group.locator('li').count(),1);
        await page.selectOption('#demoRepeater','live');
        await group.locator('li').nth(1).waitFor();
        await page.locator('.pdw-name').filter({hasText:'thermostat'}).waitFor({state:'detached'});
        assert.equal(await page.locator('.pdw-name').count(),7);
        assert.equal(await page.locator('#wifiWatch article').count(),2);
        await page.locator('.pdw-radios svg').first().waitFor();
        await page.locator('#logOutput code').waitFor({state:'attached'});
        await page.locator('#piholeWidget .ph-value').first().waitFor({state:'attached'});
        assert.equal(await page.evaluate(()=>chartList.filter(c=>c.data.datasets[0].data.length>=250).length),3);
        const first=await page.locator('#cpu').innerText();
        await page.waitForFunction(a=>document.querySelector('#cpu').innerText!==a,first);
        await page.click('#themeToggle');
        await page.click('#wpsStart');
        await page.click('#wpsCancel');
        await page.click('#toggleIframeBtn');
        await page.frameLocator('#customIframe').locator('pre').waitFor();
        await page.click('#toggleIframeBtn');
        const cards=page.locator('#wifiWatch article');
        await cards.last().locator('button').last().click();
        await page.click('#wifiWatch dialog button.danger');
        await cards.last().locator('.RECOVERING').waitFor();
        await cards.last().locator('.COOLDOWN').waitFor({timeout:15000});
        assert.equal(await cards.first().locator('.HEALTHY').count(),1);
        await page.locator('#wifiWatch .ww-bar button').first().click();
        await page.selectOption('#wifiWatch dialog select','observe');
        // Reproduce the polling pause caused by selecting text in a field.
        await page.evaluate(()=>{window.rP=true;clearTimeout(window.pT)});
        await page.click('#wifiWatch dialog button.ww-primary');
        const mode=lang==='en'?'Monitor only':'Solo monitoraggio';
        await page.locator('#wifiWatch .ww-bar span').filter({hasText:mode}).waitFor();
        assert.equal(await cards.first().locator('button').last().isDisabled(),true);
        assert.equal(await cards.first().locator('button').first().isEnabled(),true);
        await page.evaluate(()=>{window.rP=false});
        const events=page.locator('.pdw-events');
        const framed=box=>{
          const css=getComputedStyle(box);
          return ['Top','Right','Bottom','Left'].every(side=>{
            const edge='border'+side;
            return css[edge+'Style']==='solid' && parseFloat(css[edge+'Width'])>=1
              && css[edge+'Color']===css.borderTopColor && css[edge+'Color']!==css.backgroundColor;
          });
        };
        assert(await events.evaluate(framed),lang+' closed event panel border');
        await events.locator('summary').click();
        await events.locator('.pdw-logrow').first().waitFor();
        const severity=events.locator('select').nth(2);
        await severity.selectOption('warning');
        assert.equal(await events.locator('.pdw-logrow').count(),1);
        await severity.selectOption('');
        for(const width of [1280,777,390,320]){
          await page.setViewportSize({width,height:844});
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),lang+' overflow '+width);
          assert(await events.evaluate(framed),lang+' open event panel border '+width);
          assert(await events.evaluate(box=>{
            const bg=node=>getComputedStyle(node).backgroundColor;
            return bg(box)===bg(document.querySelector('#logOutput').parentElement)
              && bg(box)!==bg(document.body)
              && [...box.querySelectorAll('div,span,strong,time,summary')].every(n=>!n.clientWidth||n.scrollWidth<=n.clientWidth+1);
          }),lang+' event panel '+width);
          if(process.env.PREVIEW_DIR) {
            await page.evaluate(()=>window.scrollTo(0,0));
            await page.screenshot({path:path.join(process.env.PREVIEW_DIR,'wifi-'+lang+'-'+width+'.png')});
          }
        }
        console.log(lang,'OK: clients, radios, charts, watchdog recovery, WPS, logs, Pi-hole, terminal, 4 sizes');
        if(lang==='it'){
          await page.goto(url.href);
          await page.locator('html[lang=it] #languageSelect').waitFor();
          await page.selectOption('#languageSelect','en');
          await page.locator('html[lang=en] #languageSelect').waitFor();
          break;
        }
        await page.selectOption('#languageSelect','it');
      }
      assert.deepEqual(errors,[]);
      console.log('OK',requests,'static requests, no API or WebSocket');
    } finally { if(errors.length)console.error(errors.slice(0,6)); }
  } finally {
    if(browser) await browser.close();
    if(server) server.close();
  }
}
main().catch(e=>{console.error(e.stack.slice(0,640)); process.exitCode=1;});
