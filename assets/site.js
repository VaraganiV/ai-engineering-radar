(() => {
  const root = document.currentScript.dataset.root;
  const html = document.documentElement;
  const dark = () => html.dataset.theme ? html.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;

  const btn = document.getElementById('theme');
  const label = () => { btn.textContent = dark() ? 'Light' : 'Dark'; };
  label();
  btn.addEventListener('click', () => {
    html.dataset.theme = dark() ? 'light' : 'dark';
    try { localStorage.setItem('theme', html.dataset.theme); } catch (e) {}
    label();
    document.dispatchEvent(new Event('themechange'));
  });

  // "/" jumps to search
  addEventListener('keydown', e => {
    if (e.key !== '/' || e.metaKey || e.ctrlKey || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    e.preventDefault();
    (document.getElementById('q') || document.querySelector('.find input')).focus();
  });

  // pictures play their motion once, the first time they are seen
  const pics = document.querySelectorAll('.card, .withcover');
  const play = new IntersectionObserver(es => es.forEach(e => {
    if (!e.isIntersecting) return;
    e.target.classList.add('enter');
    play.unobserve(e.target);
    setTimeout(() => e.target.classList.remove('enter'), 3200);
  }), { threshold: .35 });
  pics.forEach(p => play.observe(p));

  // contents list: closed on small screens, current section marked on large ones
  const toc = document.querySelector('.toc');
  if (toc) {
    if (matchMedia('(max-width: 1020px)').matches) toc.querySelector('details').open = false;
    const links = new Map([...toc.querySelectorAll('a')].map(a => [a.hash.slice(1), a]));
    const seen = new IntersectionObserver(es => es.forEach(e => {
      if (!e.isIntersecting) return;
      links.forEach(a => a.removeAttribute('aria-current'));
      links.get(e.target.id)?.setAttribute('aria-current', 'true');
    }), { rootMargin: '-15% 0px -75% 0px' });
    links.forEach((_, id) => { const el = document.getElementById(id); if (el) seen.observe(el); });
  }

  // ---- reading history, kept only in this browser
  const box = {
    get(k, d) { try { return JSON.parse(localStorage.getItem('radar-' + k)) ?? d; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('radar-' + k, JSON.stringify(v)); } catch (e) {} }
  };
  const read = box.get('read', {}), saved = box.get('saved', []);
  const node = (tag, text, cls) => { const n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; return n; };

  const savedLink = document.querySelector('.savedlink');
  const showCount = () => { savedLink.textContent = saved.length ? `Saved ${saved.length}` : 'Saved'; };
  showCount();
  function saveButton(u, title) {
    const b = node('button', '', 'save');
    b.type = 'button';
    const paint = () => { const on = saved.some(s => s.u === u); b.textContent = on ? 'Saved' : 'Save'; b.setAttribute('aria-pressed', on); b.setAttribute('aria-label', (on ? 'Remove from saved: ' : 'Save for later: ') + title); };
    b.addEventListener('click', () => {
      const i = saved.findIndex(s => s.u === u);
      i < 0 ? saved.unshift({ u, t: title }) : saved.splice(i, 1);
      box.set('saved', saved); paint(); showCount();
    });
    paint();
    return b;
  }

  document.querySelectorAll('li[data-u], .feature').forEach(li => {
    const u = li.dataset.u, title = (li.querySelector('h2, h3') || li.querySelector('a')).textContent;
    if (read[u]) li.classList.add('is-read');
    const more = li.querySelector('.more');
    more ? more.after(saveButton(u, title)) : li.append(saveButton(u, title));
  });

  const art = document.querySelector('article.prose[data-u]');
  if (art) {
    const u = art.dataset.u, title = document.querySelector('h1').textContent;
    document.querySelector('.tools').append(saveButton(u, title));
    const at = () => Math.max(0, Math.min(1, (innerHeight - art.getBoundingClientRect().top) / art.offsetHeight));
    const place = box.get('place', null);
    if (new URLSearchParams(location.search).has('resume') && place && place.u === u)
      scrollTo({ top: art.getBoundingClientRect().top + scrollY + place.p * art.offsetHeight - innerHeight, behavior: 'instant' });
    let wait = 0;
    const opened = Date.now();
    const note = () => {
      wait = 0;
      const p = at();
      if (p > .85) {
        if (Date.now() - opened < 8000) { wait = setTimeout(note, 8000); return; }
        if (!read[u]) { read[u] = 1; box.set('read', read); }
        if ((box.get('place', null) || {}).u === u) box.set('place', null);
      } else if (scrollY > 200) box.set('place', { u, t: title, p });
    };
    addEventListener('scroll', () => { wait ||= setTimeout(note, 400); }, { passive: true });
  }

  // home: what is new since the last visit, and where you stopped
  const known = document.getElementById('known');
  if (known) {
    const list = JSON.parse(known.textContent), v = box.get('visit', null), now = Date.now();
    const visit = !v ? { base: list, cur: list } : now - v.t > 18e5 ? { base: v.cur, cur: list } : { base: v.base, cur: list };
    box.set('visit', { ...visit, t: now });
    const fresh = list.filter(u => !visit.base.includes(u)), place = box.get('place', null), p = document.getElementById('since');
    if (fresh.length) {
      p.append(node('strong', `${fresh.length === 80 ? '80 or more' : fresh.length} new since your last visit.`), ' ');
      document.querySelectorAll('li[data-u], .feature').forEach(li => { if (fresh.includes(li.dataset.u) && !read[li.dataset.u]) li.classList.add('is-new'); });
    }
    if (place && place.p > .05) {
      const a = node('a', place.t);
      a.href = root + place.u + '?resume';
      p.append('Continue reading: ', a);
    }
    p.hidden = !p.childNodes.length;
  }

  // catch-up page: choose the number of days
  const up = document.querySelector('.up');
  if (up) {
    const btns = [...document.querySelectorAll('.days-pick button')], hide = document.getElementById('hideread'), count = document.getElementById('upcount');
    const tail = count.textContent.replace(/^.*?up to/, 'up to');
    let n = 7;
    const show = () => {
      let total = 0;
      up.querySelectorAll('section').forEach(s => {
        let k = 0;
        s.querySelectorAll('li').forEach(li => { li.hidden = +li.dataset.age >= n || (hide.checked && li.classList.contains('is-read')); k += !li.hidden; });
        s.hidden = !k; s.querySelector('.n').textContent = k; total += k;
      });
      btns.forEach(b => b.setAttribute('aria-pressed', +b.dataset.days === n));
      count.textContent = total ? `${total} article${total === 1 ? '' : 's'} from ${n} days ${tail}` : 'Nothing left to read here. Try more days.';
    };
    const fromHash = () => { const h = +location.hash.slice(1); if (btns.some(b => +b.dataset.days === h)) n = h; show(); };
    btns.forEach(b => b.addEventListener('click', () => { n = +b.dataset.days; history.replaceState(null, '', '#' + n); show(); }));
    hide.addEventListener('change', show);
    addEventListener('hashchange', fromHash);
    fromHash();
  }

  // saved page
  const mine = document.getElementById('saved');
  if (mine) {
    const paint = () => { document.getElementById('nosaved').hidden = saved.length > 0; };
    saved.slice().forEach(s => {
      const li = document.createElement('li'), a = node('a', s.t), b = saveButton(s.u, s.t);
      a.href = root + s.u;
      if (read[s.u]) li.className = 'is-read';
      b.addEventListener('click', paint);
      li.append(a, b);
      mine.append(li);
    });
    paint();
  }

  // search page
  const q = document.getElementById('q');
  if (q) {
    const list = document.getElementById('results'), count = document.getElementById('count');
    q.value = new URLSearchParams(location.search).get('q') || '';
    q.form.addEventListener('submit', e => e.preventDefault());
    const load = fetch(root + 'search.json').then(r => { if (!r.ok) throw 0; return r.json(); });
    const el = (tag, text, cls) => { const n = document.createElement(tag); n.textContent = text; if (cls) n.className = cls; return n; };
    const run = async () => {
      const terms = q.value.toLowerCase().split(/\s+/).filter(Boolean);
      let data;
      try { data = await load; } catch (e) { count.textContent = 'Search could not load. Reload the page to try again.'; return; }
      list.replaceChildren();
      if (!terms.length) { count.textContent = data.length + ' entries to search'; return; }
      const hits = data.map(d => {
        const t = d.t.toLowerCase(), x = (d.x + ' ' + d.g).toLowerCase(), w = ' ' + d.w;
        let score = 0;
        for (const s of terms) {
          const n = t.includes(s) ? 10 : x.includes(s) ? 4 : w.includes(' ' + s) ? 1 : 0;
          if (!n) return null;
          score += n;
        }
        return { d, score };
      }).filter(Boolean).sort((a, b) => b.score - a.score);
      count.textContent = hits.length ? hits.length + (hits.length === 1 ? ' result' : ' results') : 'Nothing matches. Try one word, or a tool name.';
      for (const { d } of hits.slice(0, 60)) {
        const li = document.createElement('li'), box = document.createElement('div'), a = el('a', d.t);
        a.href = root + d.u;
        box.append(a, el('p', d.x));
        li.append(el('time', d.d), box, el('span', d.k, 'kind'));
        list.append(li);
      }
      try { history.replaceState(null, '', '?q=' + encodeURIComponent(q.value)); } catch (e) {}
    };
    q.addEventListener('input', run);
    run();
  }
})();
