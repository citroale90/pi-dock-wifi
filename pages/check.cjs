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
        const ssh=panel.locator('#demoSSH');
        const result=panel.locator('.pdw-path-form small[role=status]');
        for(const [path,source] of [['lan1','10.21.0.5'],['lan2','10.22.0.5'],['mixed','10.21.0.5 + 10.80.0.2'],['vpn','10.80.0.2'],['nat','10.80.0.2']]){
          await ssh.selectOption(path);
          const text=await result.innerText();
          assert.ok(text.includes(source));
          assert.ok(text.includes(path.startsWith('lan')?(lang==='en'?'continues':'prosegue'):(lang==='en'?'stops':'ferma')));
        }
        await panel.locator('.pdw-hours > summary').click();
        assert.match(await panel.innerText(),/WAN probes 2\/2|Sonde WAN 2\/2/);
        const findings=panel.locator('.pdw-findings');
        assert.match(await findings.innerText(),/Standby Wi-Fi · wlan3 · Ready|Wi-Fi di riserva · wlan3 · In attesa/);
        for(const [phase,label] of [['unavailable',/Unavailable|Non disponibile/],
          ['active',/Active · Channel 6 · 3 clients|Attiva · Canale 6 · 3 client/],
          ['draining',/Draining · Channel 6 · 1 client|Rientro graduale · Canale 6 · 1 client/],
          ['ready',/Ready|In attesa/]]){
          await page.selectOption('#demoStandby',phase);
          await findings.getByText(label).waitFor();
          assert.equal((await panel.innerText()).includes('(PSI) 0.4%'),phase!=='unavailable');
          assert.equal((await panel.innerText()).includes('(PSI) 12.8%'),phase!=='unavailable');
          assert.match(await panel.innerText(),/CPU weight 313|Peso CPU 313/);
          assert.equal(await findings.locator('strong').count(),phase==='active'?1:0);
        }
        for(const width of [320,390,768,1280]){
          await page.setViewportSize({width,height:900});
          assert.equal(await panel.locator('.pdw-hours-row:not(:first-child):visible').count(),48);
          assert.ok(await panel.evaluate(n=>n.scrollWidth<=n.clientWidth+1),lang+' diagnostics '+width);
        }
        await panel.locator('.pdw-hours > summary').click();
        await panel.locator('details:not(.pdw-hours) > summary').click();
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
        const low=cards.first(),recover=low.locator('button').last();
        await page.selectOption('#demoInventory','auth');
        await low.getByText(lang==='en'?'Authenticating clients':'In autenticazione',{exact:true}).waitFor();
        assert(await recover.isDisabled());
        assert.equal(await low.locator('.HEALTHY').count(),1);
        await page.selectOption('#demoInventory','missing');
        await low.locator('.UNKNOWN').waitFor();
        assert(await recover.isDisabled());
        await page.selectOption('#demoInventory','ready');
        await low.locator('.HEALTHY').waitFor();
        assert(await recover.isEnabled());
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
        const histories=page.locator('details.pdw-history');
        assert.equal(await histories.count(),3);
        for(const section of await histories.all()){
          const title=section.locator('summary'),card=section.locator(':scope > .chart-container');
          assert.equal(await card.count(),1);
          assert(await card.isHidden());
          assert(await title.evaluate(node=>{
            const css=getComputedStyle(node);
            return css.display==='list-item' && css.listStyleType!=='none'
              && getComputedStyle(node.parentElement).backgroundColor==='rgba(0, 0, 0, 0)';
          }),lang+' native disclosure');
          await title.click();
          await card.waitFor();
          await card.locator('tbody tr').first().waitFor();
          assert.equal(await card.locator('th[scope=col]').count(),4);
          await title.press('Enter');
          assert(await card.isHidden());
          await title.press('Enter');
          await card.waitFor();
        }
        await events.locator('.pdw-logrow').first().waitFor();
        const severity=events.locator('select').nth(2);
        await severity.selectOption('warning');
        assert.equal(await events.locator('.pdw-logrow').count(),1);
        await severity.selectOption('');
        for(const width of [1280,777,390,320]){
          await page.setViewportSize({width,height:844});
          await page.mouse.move(0,0);
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),lang+' overflow '+width);
          assert(await histories.evaluateAll(sections=>{
            const chart=getComputedStyle(document.querySelector('#wifiChart').closest('.chart-container'));
            const clients=document.querySelector('#clientTables table');
            const props=['backgroundColor','border','borderRadius','padding','boxShadow'];
            return sections.every(section=>{
              const card=getComputedStyle(section.querySelector(':scope > .chart-container'));
              return props.every(key=>card[key]===chart[key]) &&
                ['th','td'].every(tag=>getComputedStyle(section.querySelector(tag)).backgroundColor===
                  getComputedStyle(clients.querySelector(tag)).backgroundColor) &&
                [...section.querySelectorAll('div,span,strong,summary,table,td,button')].every(n=>!n.clientWidth||n.scrollWidth<=n.clientWidth+1);
            });
          }),lang+' history cards match traffic '+width);
          if(process.env.PREVIEW_DIR) {
            await page.evaluate(()=>window.scrollTo(0,0));
            await page.screenshot({path:path.join(process.env.PREVIEW_DIR,'wifi-'+lang+'-'+width+'.png')});
          }
        }
        for(const input of await histories.locator('input[type=search]').all()){
          const section=input.locator('xpath=ancestor::details[1]');
          await input.fill('zz_no_results');
          await section.locator('.pdw-scroll p').waitFor();
          assert(await section.locator('table').isHidden());
          await input.fill('');
          await section.locator('tbody tr').first().waitFor();
        }
        console.log(lang,'OK: clients, radios, 4 standby scenarios, PSI, charts, watchdog recovery, WPS, logs, Pi-hole, terminal, 3 history panels, 4 sizes');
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
