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

  // radar: show the headline of the mark under the pointer
  const hint = document.querySelector('.readout .hint');
  if (hint) {
    const rest = hint.textContent;
    document.querySelectorAll('.blip').forEach(b => {
      b.addEventListener('pointerenter', () => { hint.textContent = b.dataset.date + ': ' + b.dataset.title; hint.classList.add('on'); });
      b.addEventListener('pointerleave', () => { hint.textContent = rest; hint.classList.remove('on'); });
    });
  }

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
