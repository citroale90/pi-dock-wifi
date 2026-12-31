// Produce only static browser assets, never a copy of the build context.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {read, embedded, hardware, demo, at} = require('./sample.cjs');
const output = path.resolve(process.argv[2]);
fs.mkdirSync(output, {recursive:true});
assert.deepEqual(fs.readdirSync(output), []);
const write = (name, body) => fs.writeFileSync(path.join(output, name), body);
const csp = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; connect-src \'none\'; base-uri \'none\'; form-action \'none\'; img-src \'self\' data:; style-src \'self\' \'unsafe-inline\'; script-src \'self\' \'unsafe-inline\'; frame-src \'self\'">';
for (const name of ['language.css','wifi-watch.css','insights.css','router-live.css','insights.js','router-live.js'])
  write(name, read('config/wifi/'+name)+(name.startsWith('insights.')?'\n'+read('config/wifi/'+name.replace('insights','router')):''));
// Text selection can pause polling while editing a client. Always render
// the result of an explicit command, keeping automatic refresh paused.
const watch = read('config/wifi/wifi-watch.js')
  .replace('setTimeout(load,1250)', 'setTimeout(()=>load(true),1250)')
  .replace('async function load()', 'async function load(manual=false)')
  .replace('||window.rP)', '||(window.rP && !manual))');
assert(watch.includes('load(true)') && watch.includes('load(manual=false)') && watch.includes('!manual)'));
write('wifi-watch.js',watch);
write('color-license.txt',read('pages/node_modules/@kurkle/color/LICENSE.md'));
write('language.js',read('pages/language.js'));
write('simulate.js',read('pages/simulate.js'));
write('charts.js',read('pages/node_modules/chart.js/dist/chart.umd.js').replace(/\/\/# sourceMappingURL=.*/g,''));
write('chart-license.txt',read('pages/node_modules/chart.js/LICENSE.md'));
for (const lang of ['en','it']) {
  const it = lang === 'it';
  const page = it ? embedded('index.html') : read('i18n/en/index.html');
  const label = it ? 'Demo · Dati e comandi simulati' : 'Demo · Simulated data and controls';
  const html = page
    .replace(/<script>\s*const originalFetch[\s\S]*?<\/script>/,'')
    .replace(/<script>\s*\(function\(\)\{[\s\S]*?pi-dock-wifi\.local[\s\S]*?<\/script>/,'')
    .replace(/<link [^>]+https:[^>]*>/g,'')
    .replace(/<script async src="https:[^>]+><\/script>/,'<script src="charts.js"></script>')
    .replaceAll('dashboardRedirecting','false')
    .replace('<head>','<head>'+csp+'<link rel="icon" href="data:,">')
    .replace('<script defer src="/language.js"></script>', '<script src="language.js"></script><script src="sample-'+lang+'.js"></script><script src="simulate.js"></script>')
    .replace(/<button [^>]*onclick="logoutDashboard\(\)"[^>]*>.*?<\/button>/,'')
    .replace('<div class="main-content">','<div class="main-content"><div class="simulation">'+label+'</div>')
    .replace('</head>', '<style>.simulation{text-align:center;color:var(--text-secondary);font:500 13px/1.5 system-ui;padding:0 6px 12px}.special-keys{display:none!important}</style></head>')
    .replace('/cgi-bin/fastfetch.sh','system-'+lang+'.html')
    .replace(/^\/\/.*pi-dock-wifi\.local.*$/gm,'')
    .replaceAll("'/terminal/'","'console-"+lang+".html'")
    .replace(/(src|href)="\//g,'$1="')
    .replace('var temps={Sistema:',it?'var temps={Sistema:':'var temps={System:')
    .replace('chartList=[wC,sC,tC];','chartList=[wC,sC,tC];seedGraphs(chartList);');
  assert(!/pi-dock-wifi\.local|originalFetch|logoutDashboard|https:|\/auth\/|["']\/terminal\//.test(html));
  assert(html.includes('simulate.js') && html.includes('charts.js') && html.includes(label));
  write(it?'it.html':'index.html', html);
  write('sample-'+lang+'.js','const sample='+JSON.stringify({...demo(it),at})+';');
  write('system-'+lang+'.html',hardware(it).replace('<head>','<head>'+csp));
  write('console-'+lang+'.html','<!doctype html><html lang="'+lang+'"><head><meta charset="utf-8">'+csp+
    '<style>body{background:#11151e;color:#a6e3bc;font:14px/1.6 monospace;padding:1em}pre{white-space:pre-wrap}</style></head><body><pre>'+
    (it?'Anteprima del terminale · sola lettura':'Terminal preview · read only')+
    '\n\n$ iw dev\nphy#2\n    Interface wlan3\n    type managed\nphy#1\n    Interface wlan1\n    type AP\n    channel 36 (5180 MHz), 80 MHz\nphy#0\n    Interface wlan0\n    type AP\n    channel 6 (2437 MHz), 20 MHz'+
    '\n\n$ head -1 /proc/pressure/cpu\nsome avg10=0.28 avg60=0.40 avg300=0.38 total=2604855'+
    '\n\n$ ip -brief addr show br0\nbr0    UP    192.0.2.1/24</pre></body></html>');
}
