const {chromium}=require('playwright'),fs=require('fs'),assert=require('node:assert/strict');
const path=require('path');
process.chdir(path.join(__dirname,'..'));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try{
 const p=await browser.newPage({viewport:{width:390,height:880},hasTouch:true});p.setDefaultTimeout(3800);
 let count=0,mode=0,errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',async r=>{
  const u=new URL(r.request().url()),a=u.pathname;
  if(u.hostname!=='test.invalid')return r.abort();
  if(a==='/')return r.fulfill({contentType:'text/html',body:process.env.WIFI_LAB_HTML?fs.readFileSync(process.env.WIFI_LAB_HTML,'utf8'):fs.readFileSync('Dockerfile','utf8').split("tee /var/www/status/index.html > /dev/null <<'END_SCRIPT'\n")[1].split('\nEND_SCRIPT')[0]});
  if(/^\/(wifi-watch|router-live|insights|language)\.(js|css)$/.test(a))return r.fulfill({path:path.resolve('config/wifi/'+a.slice(1))});
  if(a==='/cgi-bin/stats.sh'){
   count++;if(mode===3)return r.fulfill({status:503,body:'test'});
   const rows=[{mac:'02:aa:00:00:00:01',hostname:'Archivio',ip:'192.0.2.23',rssi:-54},{mac:'02:aa:00:00:00:02',hostname:'Computer',ip:'192.0.2.9',rssi:-69}];
   if(mode===1)rows[0].ip='192.0.2.56';
   if(mode===2)rows.splice(0,1);
   if(mode===4)rows.length=0;
   const wifi={garden:{rx:20,tx:32,info:{client_count:rows.length,ssid:'Lab'},temp:53,hostapd:{channel:36,width:80}}};
   return r.fulfill({json:{uptime:'2h',cpu:12,temp:50,ram:25,wifi,clients:{garden:rows}}});
  }
  return r.abort();
 });
 await p.goto('https://test.invalid/');
 const rows=p.locator('#clientTables tbody tr'),o=p.locator('.pdw-order');
 await rows.first().waitFor();
 await p.locator('.pdw-tools button').click();
 assert.equal(await o.locator('li').count(),9);
 const stations=o.locator('li[data-key="stations"]');
 for(const position of [2,1]){
  const up=stations.locator('button').first();
  if(position===2) await up.press('Enter');
  else {
    // The first keyboard action reinserts the focused row. Wait for the
    // browser to lay out its new hit target before switching to the mouse.
    await up.scrollIntoViewIfNeeded();
    assert.ok(await up.evaluate(e=>document.activeElement===e));
    await up.click();
  }
  await o.locator('li[data-key="stations"]:nth-child('+position+')').waitFor();
 }
 assert.equal(await o.locator('li').first().getAttribute('data-key'),'stations');
 await p.locator('.pdw-actions .primary').click();
 await p.reload();await rows.first().waitFor();
 assert.equal(await p.locator('[data-category="stations"]').evaluate(e=>e.style.order),'1');
 await p.locator('.pdw-sort').first().click();assert.match(await rows.first().innerText(),/192\.0\.2\.9/);
 await p.locator('#searchInput').fill('Arch');
 assert.equal(await rows.count(),1);
 await rows.first().evaluate(e=>{e.dataset.keep=1;window.getSelection().selectAllChildren(e.children[1]);});
 mode=1;await p.getByText('192.0.2.56',{exact:true}).waitFor();
 assert.equal(await rows.first().getAttribute('data-keep'),'1');
 mode=2;await rows.first().waitFor({state:'detached'});
 assert.equal(await p.locator('#searchInput').inputValue(),'Arch');
 await p.locator('#searchInput').fill('');mode=0;await rows.nth(1).waitFor();
 await p.locator('.pdw-tools button').click();
 const a=await o.locator('li').nth(2).locator('span').first().boundingBox(),b=await o.locator('li').nth(1).boundingBox();
 await p.mouse.move(a.x+12,a.y+10);await p.mouse.down();await p.mouse.move(b.x+19,b.y+12,{steps:10});await p.mouse.up();
 assert.equal(await o.locator('li').nth(1).getAttribute('data-key'),'overview');
 await p.locator('.pdw-actions .primary').click();
 for(const width of [320,360,390,663,768,1024,1440]){
   await p.setViewportSize({width,height:890});
   assert.ok(await p.locator('.header-right button').last().evaluate(e=>e.getBoundingClientRect().right<=window.innerWidth),'header '+width);
   const issues=await p.evaluate(()=>[...document.querySelectorAll('.pdw-tools,#clientTables, #clientTables th, #clientTables td')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>[e.tagName,e.clientWidth,e.scrollWidth]));
   assert.deepEqual(issues,[],width+'px');

 }
 mode=3;
 await p.locator('.pdw-fresh[data-live="0"]').waitFor();
 assert.equal(await rows.count(),2);
 mode=4; await p.locator('.pdw-fresh[data-live="1"]').waitFor();
 await p.locator('.pdw-empty').waitFor();
 assert.equal(await rows.count(),0);
 mode=0;await rows.nth(1).waitFor();
 assert.match(await rows.first().innerText(),/192\.0\.2\.9/);
 await p.locator('.pdw-sort').last().click();
 assert.match(await rows.first().innerText(),/Archivio/);
 await p.locator('.pdw-sort').last().click();
 assert.match(await rows.first().innerText(),/Computer/);
 console.log('error handling, empty AP, live rejoin, signal, events, sorting, persistence, search, changing IP, join/leave, no CDN, 7 widths OK',count,errors);assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1;});
