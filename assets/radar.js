(() => {
  const scope = document.querySelector('.scope'), svg = scope.querySelector('.radar'), tip = scope.querySelector('.tip');
  const DAYS = +scope.dataset.days, latest = new Date(scope.dataset.latest + 'T00:00:00Z');
  const INNER = 52, OUTER = 262, STEP = (OUTER - INNER) / DAYS;
  const when = document.getElementById('when'), out = document.getElementById('date'), play = document.getElementById('play'), sweep = document.getElementById('sweep');
  const found = scope.querySelector('.found'), name = document.getElementById('listname');
  const chips = [...scope.querySelectorAll('.chips button')];
  const blips = [...svg.querySelectorAll('.blip')].map(el => ({ el, age: +el.dataset.n, rad: (el.dataset.a - 90) * Math.PI / 180, topic: el.dataset.s }));
  let topic = '', timer = 0;

  // "back" is how many days before the latest article the chart is showing
  function show(back) {
    const d = new Date(latest - back * 864e5), fmt = o => d.toLocaleDateString('en-GB', { timeZone: 'UTC', ...o });
    out.textContent = fmt({ day: 'numeric', month: 'long', year: 'numeric' });
    svg.querySelector('.now').textContent = d.getUTCDate();
    svg.querySelector('.nowm').textContent = fmt({ month: 'short' }).slice(0, 3);
    const count = {}, live = [];
    for (const b of blips) {
      const age = b.age - back, on = age >= 0 && age < DAYS;
      const r = INNER + (Math.max(-.5, Math.min(age, DAYS)) + .5) * STEP;
      b.el.style.transform = `translate(${(320 + r * Math.cos(b.rad)).toFixed(1)}px,${(320 + r * Math.sin(b.rad)).toFixed(1)}px)`;
      b.el.classList.toggle('off', !on);
      b.el.classList.toggle('dim', on && !!topic && b.topic !== topic);
      if (on) { count[b.topic] = (count[b.topic] || 0) + 1; if (!topic || b.topic === topic) live.push(b); }
    }
    chips.forEach(c => { c.lastElementChild.textContent = count[c.dataset.s] || 0; });
    live.sort((a, b) => a.age - b.age);
    found.replaceChildren(...live.slice(0, 6).map(b => {
      const li = document.createElement('li'), sw = document.createElement('i'), a = document.createElement('a');
      sw.className = 'sw t-' + b.topic; a.href = b.el.getAttribute('href'); a.textContent = b.el.dataset.t;
      li.append(sw, a);
      return li;
    }));
  }
  const back = () => DAYS - 1 - when.value;

  function stop() { clearInterval(timer); timer = 0; play.textContent = 'Replay four weeks'; svg.classList.remove('playing'); }
  play.addEventListener('click', () => {
    if (timer) return stop();
    if (+when.value === DAYS - 1) when.value = 0;
    show(back());
    play.textContent = 'Pause';
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) svg.classList.add('playing');
    timer = setInterval(() => {
      if (+when.value >= DAYS - 1) return stop();
      when.value = +when.value + 1;
      show(back());
    }, 400);
  });
  when.addEventListener('input', () => { stop(); show(back()); });

  if (matchMedia('(prefers-reduced-motion: reduce)').matches) sweep.hidden = true;
  sweep.addEventListener('click', () => { sweep.textContent = svg.classList.toggle('still') ? 'Start the sweep' : 'Stop the sweep'; });

  chips.forEach(c => c.addEventListener('click', () => {
    topic = topic === c.dataset.s ? '' : c.dataset.s;
    chips.forEach(x => x.setAttribute('aria-pressed', String(x.dataset.s === topic)));
    name.textContent = topic ? 'Newest in ' + c.childNodes[1].textContent.trim() : 'Newest articles';
    show(back());
  }));

  blips.forEach(({ el }) => {
    el.addEventListener('pointerenter', e => {
      if (e.pointerType === 'touch') return;
      const box = svg.parentElement.getBoundingClientRect(), m = el.getBoundingClientRect(), x = m.left - box.left + m.width / 2;
      const when_ = document.createElement('small');
      when_.textContent = el.dataset.d;
      tip.replaceChildren(when_, el.dataset.t);
      tip.hidden = false;
      tip.style.left = Math.max(0, Math.min(x - tip.offsetWidth / 2, box.width - tip.offsetWidth)) + 'px';
      const above = m.top - box.top - tip.offsetHeight - 8;
      tip.style.top = (above < 0 ? m.bottom - box.top + 8 : above) + 'px';
    });
    el.addEventListener('pointerleave', () => { tip.hidden = true; });
  });
})();
