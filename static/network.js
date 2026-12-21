document.addEventListener('click', event => {
    const button = event.target.closest('.locate');
    if (!button) return;
    const box = button.closest('fieldset');
    const status = box.querySelector('small');
    const fail = () => status.textContent = 'Location unavailable. Enter coordinates manually.';
    if (!navigator.geolocation) return fail();
    status.textContent = 'Finding location...';
    navigator.geolocation.getCurrentPosition(({coords}) => {
      box.querySelector('[name=lat]').value = coords.latitude;
      box.querySelector('[name=lon]').value = coords.longitude;
      box.querySelector('[name=lat]').dispatchEvent(new Event('input', {bubbles:true}));
      status.textContent = 'Coordinates filled.';
    }, fail, {timeout:10000});
});

// Reuse authenticated, server-rendered views. Never merge a different session's HTML.
document.addEventListener('submit', event => {
  const form = event.target;
  if (form.getAttribute('action') !== '/new' || form.elements.submission) return;
  const token = document.createElement('input');
  token.type = 'hidden';
  token.name = 'submission';
  token.value = Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
  form.append(token);
});

const live = document.querySelector('main[data-live]');
if (live) {
  const warning = document.createElement('small');
  warning.setAttribute('role', 'status');
  live.before(warning);
  const dirty = new WeakSet();
  live.addEventListener('input', e => { if (e.target.form) dirty.add(e.target.form); });
  const csrf = doc => doc.querySelector('meta[name=csrf-token]')?.content;
  let previous = live.innerHTML;
  let timer, busy = false;
  async function refresh() {
    if (busy) return;
    if (document.hidden || live.querySelector('.manager:focus-within') || live.querySelector('.manager input[type=search]')?.value) {
      timer=setTimeout(refresh,5000);return;
    }
    clearTimeout(timer);
    busy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(location.href, {cache:'no-store', signal:controller.signal});
      if (response.redirected || [401,403,404].includes(response.status)) {
        location.replace('/dashboard');
        return;
      }
      if (!response.ok) throw Error();
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const fresh = doc.querySelector('main[data-live]');
      if (fresh?.dataset.live !== live.dataset.live || csrf(doc) !== csrf(document)) {
        location.reload();
        return;
      }
      warning.textContent = '';
      if (previous === fresh.innerHTML) return;
      previous = fresh.innerHTML;
      // Keep only unchanged forms, including selected files and edits.
      const forms = Array.from(fresh.querySelectorAll('form'));
      const focus = document.activeElement;
      for (const form of live.querySelectorAll('form')) {
        if (!dirty.has(form) && !form.contains(focus)) continue;
        const i = forms.findIndex(next => next.isEqualNode(form));
        if (i >= 0) forms.splice(i, 1)[0].replaceWith(form);
      }
      for (const detail of live.querySelectorAll('details[open]')) {
        const match = Array.from(fresh.querySelectorAll('details')).find(
          d => d.querySelector('summary')?.textContent === detail.querySelector('summary')?.textContent);
        if (match) match.open = true;
      }
      live.replaceChildren(...fresh.childNodes);
      window.initializeTables?.();
      if (live.contains(focus)) focus.focus({preventScroll:true});
      const points = doc.querySelector('.pts');
      if (points) document.querySelector('.pts').textContent = points.textContent;
    } catch {
      warning.textContent = 'Live updates interrupted. Retrying...';
    } finally {
      busy = false;
      clearTimeout(timeout);
      timer = setTimeout(refresh, 2000);
    }
  }
  window.addEventListener('online', refresh);
  window.addEventListener('pageshow', refresh);
  timer = setTimeout(refresh, 2000);
}
