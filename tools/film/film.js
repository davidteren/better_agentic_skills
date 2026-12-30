// What every film shares. Every movement is one animation over the full film, so a frame depends only on its time.
let END = 50, SHIFT = 0;   // seconds. SHIFT moves every later call, so a new opening does not change the rest
const OUT = 'cubic-bezier(.16, 1, .3, 1)', MOVE = 'cubic-bezier(.65, 0, .2, 1)';
const make = (cls, text, to = document.body, tag = 'div') => { const e = document.createElement(tag); e.className = cls; e.textContent = text || ''; to.append(e); return e; };

// steps: [start, end, value]. Between two steps the last value holds.
function move(el, prop, first, steps, ease = OUT) {
  const k = [{ offset: 0, [prop]: first }]; let v = first;
  for (const [a, b, to] of steps) { k.push({ offset: Math.min(1, (a + SHIFT) / END), [prop]: v, easing: ease }, { offset: Math.min(1, (b + SHIFT) / END), [prop]: to }); v = to; }
  k.push({ offset: 1, [prop]: v });
  el.animate(k, { duration: END * 1000, fill: 'both' });
}
const show = (el, a, b = END) => move(el, 'opacity', 0, b < END ? [[a, a + .25, 1], [b - .2, b, 0]] : [[a, a + .25, 1]], 'linear');
const title = (text, a, b, cls = '') => { const h = make(cls, text, document.body, 'h1'); show(h, a, b); move(h, 'translate', '0 26px', [[a, a + .7, '0 0']]); return h; };

window.seek = s => document.getAnimations().forEach(a => { a.pause(); a.currentTime = s * 1000; });
window.length_s = () => END;
