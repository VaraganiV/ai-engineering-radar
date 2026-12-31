import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';

const nodes = [...document.querySelectorAll('.mermaid')];
const source = nodes.map(n => n.textContent);

async function draw() {
  const css = getComputedStyle(document.documentElement), v = n => css.getPropertyValue(n).trim();
  mermaid.initialize({
    startOnLoad: false, theme: 'base', flowchart: { useMaxWidth: false },
    themeVariables: {
      fontFamily: 'Schibsted Grotesk, system-ui, sans-serif', fontSize: '15px', background: v('--paper'),
      primaryColor: v('--shoal'), primaryTextColor: v('--ink'), primaryBorderColor: v('--ink-2'), lineColor: v('--ink-2'),
      secondaryColor: v('--buff'), tertiaryColor: v('--paper'), clusterBkg: v('--paper'), clusterBorder: v('--rule'),
      edgeLabelBackground: v('--paper'), textColor: v('--ink')
    }
  });
  for (let i = 0; i < nodes.length; i++) {
    try {
      const { svg } = await mermaid.render('diagram' + i + Date.now(), source[i]);
      nodes[i].innerHTML = svg;
      nodes[i].classList.add('drawn');
      // shrink slightly wide diagrams to fit; very wide ones scroll so the text stays readable
      const pic = nodes[i].firstElementChild, room = nodes[i].parentElement.clientWidth - 36, wide = pic.viewBox.baseVal.width;
      if (wide > room && wide < room * 1.45) { pic.style.width = room + 'px'; pic.style.height = 'auto'; }
    } catch (e) { nodes[i].textContent = source[i]; }
  }
}
document.fonts.ready.then(draw);
document.addEventListener('themechange', draw);
