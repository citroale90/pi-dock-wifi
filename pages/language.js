// The two Pages projects share an origin. Keep preferences scoped to the demo.
(() => {
  const key = 'pdw-demo-language';
  const lang = document.documentElement.lang;
  const it = lang === 'it';
  const url = new URL(location.href);
  const target = l => new URL(l === 'it' ? 'it.html' : './', location.href);
  function open(l, remember) {
    const next = target(l);
    next.hash = location.hash;
    try {
      if (remember) localStorage.setItem(key, l);
    } catch { next.searchParams.set('lang', l); }
    location.replace(next.href);
  }
  const override = url.searchParams.get('lang');
  let active = 'en';
  try { active = localStorage.getItem(key) === 'it' ? 'it' : 'en'; } catch {}
  if (['en','it'].includes(override)) active = override;
  if (active !== lang) return open(active, false);
  document.addEventListener('DOMContentLoaded', () => {
    const theme = document.getElementById('themeToggle');
    const box = document.createElement('label');
    box.className = 'pdw-language';
    const badge = document.createElement('span');
    badge.setAttribute('aria-hidden', 'true');
    badge.textContent = it ? '🇮🇹 IT' : '🇬🇧 EN';
    const select = document.createElement('select');
    select.id = 'languageSelect';
    select.autocomplete = 'off';
    select.setAttribute('aria-label', it ? 'Lingua della pagina' : 'Page language');
    select.add(new Option('🇬🇧 English', 'en'));
    select.add(new Option('🇮🇹 Italiano', 'it'));
    select.value = lang;
    box.append(badge, select);
    (document.querySelector('.theme-control .theme-label') || theme).before(box);
    select.onchange = () => {
      open(select.value, true);
    };
  });
})();
