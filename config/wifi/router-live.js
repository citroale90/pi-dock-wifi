/* Dashboard layout and station list. Keep the terminal and chart nodes alive. */
'use strict';
const liveRouter = (() => {
  const it = document.documentElement.lang !== 'en';
  const tr = (italian, english) => it ? italian : english;
  const by = id => document.getElementById(id);
  const el = (type,cls,text) => {
    const n=document.createElement(type);
    if(cls)n.className=cls;
    if(text!=null)n.textContent=text;
    return n;
  };
  const button = (text,act,cls='btn-sm')=>{
    const b=el('button',cls,text);
    b.type='button'; b.onclick=act; return b;
  };
  const read = key => {try{return JSON.parse(localStorage.getItem('pdw.'+key));}catch{return null;}};
  const save = (key,value)=>{try{localStorage.setItem('pdw.'+key,JSON.stringify(value));return true;}catch{return false;}};
  const layout=document.querySelector('.main-content');
  const sections=new Map();
  const labels=new Map();
  const items=[
    ['hardware','fastfetchIframe',tr('Sistema','System')],
    ['overview','uptime',tr('Risorse','Resources')],
    ['stations','clientTables'],['ap','hostapdPanel'],['wps','wpsPanel'],
    ['dns','piholeWidget'],['traffic','wifiChart'],['log','logOutput'],
    ['terminal','toggleIframeBtn',tr('Terminale','Terminal')]
  ];
  for(const [key,id,label] of items){
    const sec=by(id)?.closest('.section,.stat-grid,.fastfetch-box');
    if(!sec)continue;
    sections.set(key,sec); labels.set(key,label||sec.querySelector('.section-title').textContent.trim());
    sec.dataset.category=key;
  }
  const defaults=[...sections.keys()];
  const clean=arr=>[...new Set([...(Array.isArray(arr)?arr:[]),...defaults])].filter(k=>sections.has(k));
  let order=clean(read('categories.1')),draft;
  const prefs=key=>new Set((Array.isArray(read(key))?read(key):[]).filter(k=>sections.has(k)));
  let hidden=prefs('hidden.1'), folded=prefs('folded.1'), selection;
  for(const [key,sec] of sections){
    let caption=sec.querySelector(':scope > .section-title');
    if(!caption){caption=el('div','section-title pdw-caption',labels.get(key));sec.prepend(caption);}
    const toggle=button('',()=>{
      folded.has(key)?folded.delete(key):folded.add(key);
      save('folded.1',[...folded]);apply();
    },'pdw-fold');
    toggle.setAttribute('aria-label',labels.get(key));
    caption.append(toggle);
  }
  function apply(){
    order.forEach((key,i)=>{
      const sec=sections.get(key),fold=folded.has(key);
      sec.style.order=i+1;sec.hidden=hidden.has(key);
      sec.classList.toggle('pdw-folded',fold);
      const toggle=sec.querySelector('.pdw-fold');
      toggle.textContent=fold?'＋':'−';toggle.setAttribute('aria-expanded',String(!fold));
    });
    window.dispatchEvent(new Event('resize'));
  }
  const head=el('div','pdw-tools'),state=el('span','pdw-fresh',tr('Connessione…','Connecting…'));
  const dialog=el('dialog','pdw-order'),list=el('ol'),title=el('h2',null,tr('Ordina categorie','Arrange sections'));
  title.id='pdw-sort-title'; dialog.setAttribute('aria-labelledby',title.id);
  const tip=el('p',null,tr('Trascina le righe o usa le frecce. L’ordine resta su questo browser.','Drag rows or use the arrows. The order stays in this browser.'));
  const actions=el('div','pdw-actions');
  const say=el('span','pdw-sr'); say.setAttribute('aria-live','polite');
  const edit=button(tr('Ordina categorie','Arrange sections'),()=>{
    draft=order.slice();selection=new Set(hidden);render();dialog.showModal();
  });
  const dragIcon='<svg aria-hidden="true" viewBox="0 0 16 24" fill="currentColor">'+
    [5,12,19].flatMap(y=>[5,11].map(x=>'<circle cx="'+x+'" cy="'+y+'" r="1.6"/>')).join('')+'</svg>';
  edit.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 6h12M3 12h8M3 18h5M18 10v10m-3-3 3 3 3-3"/></svg>');
  head.append(state,edit);layout.prepend(head);apply();
  actions.append(button(tr('Ripristina','Reset'),()=>{draft=defaults.slice();selection.clear();render();}),
    button(tr('Annulla','Cancel'),()=>dialog.close()),
    button(tr('Salva','Save'),()=>{
      order=draft.slice();hidden=selection;save('hidden.1',[...hidden]);apply();
      if(!save('categories.1',order))edit.title=tr('Ordine temporaneo','Temporary order');
      dialog.close();
    },'btn-sm primary'));
  dialog.append(title,tip,list,say,actions);document.body.append(dialog);
  function move(key,to){
    const from=draft.indexOf(key);
    if(from===to||to<0||to>=draft.length)return;
    draft.splice(from,1);draft.splice(to,0,key);
    const row=list.children[from];
    list.insertBefore(row,list.children[to+(to>from?1:0)]||null);
    [...list.children].forEach((item,i)=>{
      item.children[1].disabled=!i;item.children[2].disabled=i===draft.length-1;
    });
    say.textContent=labels.get(key)+' '+(to+1)+' / '+draft.length;
  }
  function render(){
    list.replaceChildren();
    draft.forEach((key,i)=>{
      const row=el('li'),handle=el('span','pdw-handle');
      handle.innerHTML=dragIcon; handle.append(document.createTextNode(labels.get(key)));
      row.dataset.key=key;row.append(handle);
      for(const delta of [-1,1]){
        const b=button(delta<0?'↑':'↓',()=>{
          move(key,draft.indexOf(key)+delta);
          (b.disabled?row.children[delta<0?2:1]:b).focus();
        });
        b.disabled=delta<0?!i:i===draft.length-1;
        b.setAttribute('aria-label',(delta<0?tr('Alza ','Move up '):tr('Abbassa ','Move down '))+labels.get(key));
        row.append(b);
      }
      const visible=el('input');visible.type='checkbox';visible.checked=!selection.has(key);
      visible.setAttribute('aria-label',tr('Mostra ','Show ')+labels.get(key));
      visible.onchange=()=>visible.checked?selection.delete(key):selection.add(key);
      row.append(visible);
      handle.onpointerdown=e=>{
        if(e.button!==0||!e.isPrimary)return;
        e.preventDefault();row.classList.add('pdw-drag');
        list.setPointerCapture(e.pointerId);
        list.onpointermove=ev=>{
          const rect=list.getBoundingClientRect();
          if(ev.clientY<rect.top+16)list.scrollTop-=12;
          if(ev.clientY>rect.bottom-16)list.scrollTop+=12;
          const rows=[...list.children], to=rows.findIndex(n=>ev.clientY<n.getBoundingClientRect().bottom);
          move(key,to<0?rows.length-1:to);
        };
        list.onlostpointercapture=()=>{row.classList.remove('pdw-drag');list.onpointermove=null;};
      };
      list.append(row);
    });
  }
  const live=el('span','pdw-clients');
  sections.get('stations').querySelector('.section-title').insertBefore(live,sections.get('stations').querySelector('.pdw-fold'));
  const fields=['ip','hostname','mac','rssi'];
  const names=['IP','Hostname','MAC',tr('Segnale','Signal')];
  const collator=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'});
  const cache=read('clientSort.1');
  let sort=fields.includes(cache?.key)?{key:cache.key,dir:cache.dir===-1?-1:1}:null;
  let at=0;
  function mark(ok){
    if(ok)at=Date.now();
    const old=!ok||Date.now()-at>5000;
    state.dataset.live=old?'0':'1';
    state.textContent=(old?tr('Dati in attesa','Waiting for data'):tr('In diretta','Live'))+
      (at?' · '+new Date(at).toLocaleTimeString(it?'it-IT':'en-GB'):'');
  }
  setInterval(()=>{if(!document.hidden&&Date.now()-at>5000)mark(false);},2000);
  function compare(a,b){
    if(!sort)return 0;
    const k=sort.key;
    const empty=v=>v==null||v===''||(k==='rssi'&&Number(v)<=-999);
    if(empty(a[k])!==empty(b[k]))return empty(a[k])?1:-1;
    const n=k==='rssi'?Number(a[k])-Number(b[k]):collator.compare(a[k],b[k]);
    return n*sort.dir||collator.compare(a.mac,b.mac);
  }
  const groups=new Map(),tableRoot=by('clientTables');
  const empty=el('p','pdw-empty');tableRoot.append(empty);
  function group(iface){
    const block=el('div','interface-block'),header=el('div','interface-header');
    const tag=el('span','iface-tag',iface+bL(iface)),ssid=el('span'),count=el('span');
    header.append(tag,ssid,count);
    const table=el('table'),trh=el('tr'),body=el('tbody'),thead=el('thead');
    fields.forEach((key,i)=>{
      const th=el('th');th.scope='col';
      const b=button(names[i],()=>{
        sort={key,dir:sort?.key===key?-sort.dir:key==='rssi'?-1:1};
        save('clientSort.1',sort);rCT(allC);
      },'pdw-sort');
      th.append(b);trh.append(th);
    });
    thead.append(trh);table.append(thead,body);block.append(header,table);tableRoot.append(block);
    const g={block,body,ssid,count,trh,rows:new Map()};groups.set(iface,g);return g;
  }
  function replace(node,text){if(node.textContent!==text)node.textContent=text;}
  let previousKeys=null,expanded=null;
  function draw(clients,wd){
    if(wd)lWD=wd;
    const details=window.wifiDetails;
    const associated=new Set(clients.map(c=>c.mac));
    const keys=new Set(clients.map(c=>c.iface+'|'+c.mac));
    if(!keys.has(expanded))expanded=null;
    const q=by('searchInput').value.trim().toLowerCase(), filtered=new Map();
    for(const c of clients){
      const proxy=details?.repeater?.(c,associated);
      const ip=proxy?.ip||c.ip;
      const matches=s=>String(s||'').toLowerCase().includes(q);
      if(q&&![ip,c.mac,c.hostname,c.iface,details?.alias(c.mac)].some(matches)&&
        !proxy?.children.some(d=>[d.mac,d.ip,d.hostname].some(matches)))continue;
      if(!filtered.has(c.iface))filtered.set(c.iface,[]);
      filtered.get(c.iface).push({...c,proxy,ip,ip_source:proxy?'proxy':c.ip_source,original:c.hostname,hostname:details?.alias(c.mac)||c.hostname});
    }
    const total=[...filtered.values()].reduce((s,a)=>s+a.length,0);
    replace(live,q?total+' / '+clients.length:String(total));
    empty.hidden=total>0;
    replace(empty,q?tr('Nessuna corrispondenza','No matches'):tr('Nessun client associato','No associated clients'));
    for(const [key,g] of groups)if(!filtered.has(key)){g.block.remove();groups.delete(key);}
    for(const iface of [...filtered.keys()].sort(collator.compare)){
      const g=groups.get(iface)||group(iface), clientsHere=filtered.get(iface).sort(compare);
      const data=lWD[iface]||{},temp=data.temp;
      replace(g.ssid,'SSID · '+(data.info?.ssid||'—'));
      replace(g.count,tr('Client','Clients')+' · '+clientsHere.length+(temp!=null&&isFinite(temp)?' · '+Number(temp).toFixed(1)+' °C':''));
      [...g.trh.children].forEach((th,i)=>{
        const value=sort?.key!==fields[i]?'none':sort.dir===1?'ascending':'descending';
        if(th.getAttribute('aria-sort')!==value)th.setAttribute('aria-sort',value);
      });
      const keep=new Set(clientsHere.map(x=>x.mac));
      for(const [mac,row] of g.rows)if(!keep.has(mac)){row.extra?.remove();row.remove();g.rows.delete(mac);}
      let j=0;
      clientsHere.forEach(x=>{
        const key=iface+'|'+x.mac;
        let row=g.rows.get(x.mac);
        if(!row){
          row=el('tr');for(const label of names){const cell=el('td');cell.dataset.label=label;row.append(cell);}
          if(previousKeys&&!previousKeys.has(key))row.classList.add('pdw-new');
          row.trigger=button('',()=>{
            expanded=expanded===key?null:key;rCT(allC);
          },'pdw-name');
          row.badge=el('small','pdw-proxy');
          row.children[1].append(row.trigger,row.badge);
          g.rows.set(x.mac,row);
        }
        const cells=row.children;
        if(row.prevIp!==x.ip+'|'+x.ip_source){
          cells[0].innerHTML=clientIpLabel(x);row.prevIp=x.ip+'|'+x.ip_source;
        }
        row.badge.hidden=!x.proxy;
        replace(row.badge,x.proxy?tr('Ripetitore','Repeater')+' · '+x.proxy.count+' '+tr('client',x.proxy.count===1?'client':'clients')+' · '+
          (x.proxy.source==='direct'?tr('Diretta','Live'):tr('Stima','Estimate')):'');
        row.trigger.setAttribute('aria-expanded',String(key===expanded));
        row.trigger.title=tr('Dettagli e nome visualizzato','Details and display name');
        replace(row.trigger,x.hostname||tr('Nome non comunicato','No hostname'));
        replace(cells[2],x.mac);
        if(row.prevRssi!==x.rssi){cells[3].innerHTML=rB(x.rssi)||'—';row.prevRssi=x.rssi;}
        if(g.body.children[j]!==row)g.body.insertBefore(row,g.body.children[j]||null);
        j++;
        if(expanded===key&&details){
          if(!row.extra){
            row.extra=el('tr','pdw-expanded');
            const cell=el('td');cell.colSpan=4;row.extra.append(cell);
          }
          if(g.body.children[j]!==row.extra)g.body.insertBefore(row.extra,g.body.children[j]||null);
          details.populate(row.extra.firstChild,x);
          j++;
        }else row.extra?.remove();
      });
    }
    previousKeys=keys;
  }
  return {draw,mark,el,button,read,save,tr,sections};
})();
function rCT(clients,wd){liveRouter.draw(clients,wd);}
