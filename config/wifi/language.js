// UI preference only. The server still chooses APP_LANGUAGE without this cookie.
(() => {
  'use strict';
  const theme = document.getElementById('themeToggle');
  if (!theme) return;
  const active = document.documentElement.lang;
  const it = active === 'it';
  const cookie = 'pdw_language';
  function preference() {
    try {
      return document.cookie.match(/(?:^|;\s*)pdw_language=(it|en)(?:;|$)/)?.[1] || '';
    } catch { return ''; }
  }
  const box = document.createElement('label');
  box.className = 'pdw-language';
  const badge = document.createElement('span');
  badge.setAttribute('aria-hidden', 'true');
  badge.textContent = it ? '🇮🇹 IT' : '🇬🇧 EN';
  const select = document.createElement('select');
  select.id = 'languageSelect';
  select.setAttribute('aria-label', it ? 'Lingua della pagina' : 'Page language');
  select.autocomplete = 'off';
  select.add(new Option('🇮🇹 Italiano', 'it'));
  select.add(new Option('🇬🇧 English', 'en'));
  select.add(new Option(it ? 'Predefinita del server' : 'Server default', ''));
  function sync() {
    select.value = preference();
    box.title = select.selectedOptions[0].textContent;
  }
  box.append(badge, select);
  (document.querySelector('.theme-control .theme-label') || theme).before(box);
  sync();
  window.addEventListener('pageshow', sync);

  // Carry only the theme through this reload, never form fields or terminal data.
  const key = 'pdw.language.theme';
  try {
    const saved = sessionStorage.getItem(key);
    sessionStorage.removeItem(key);
    if ((saved === 'dark' || saved === 'light') && saved !== document.documentElement.dataset.theme)
      theme.click();
  } catch { /* Optional, e.g. when storage is disabled. */ }

  select.addEventListener('change', () => {
    const next = select.value;
    if (!['', 'it', 'en'].includes(next)) return sync();
    const reload = next !== active;
    const terminal = document.getElementById('customIframe');
    if (reload && terminal?.getAttribute('src') &&
        !confirm(it ? 'Cambiare lingua ricarica la pagina e chiude il terminale. Continuare?' :
                      'Changing language reloads the page and closes the terminal. Continue?')) {
      return sync();
    }
    try {
      document.cookie = cookie + '=' + next + '; Path=/; Max-Age=' +
        (next ? 31536000 : 0) + '; SameSite=Lax' + (location.protocol === 'https:' ? '; Secure' : '');
      if (preference() !== next) throw new Error();
    } catch {
      sync();
      alert(it ? 'Abilita i cookie per salvare la lingua.' : 'Enable cookies to save the language.');
      return;
    }
    sync();
    if (!reload) return;
    try { sessionStorage.setItem(key, document.documentElement.dataset.theme); } catch {}
    location.reload();
  });
})();
