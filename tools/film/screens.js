// What the films with mocked screens share. These films have no sound: the words are on the screen, from <film>.lines.js.
END = LENGTH;
SAY.forEach(([at, text], i) => {
  const s = make('say', text); s.style.zIndex = 4; show(s, at, i + 1 < SAY.length ? SAY[i + 1][0] : LENGTH);
});
const put = (cls, text, to, x, y, css = '') => { const e = make(cls + ' abs', text, to); e.style.cssText = `left:${x}px;top:${y}px;${css}`; return e; };
const enter = (e, a, from = '0 18px') => { show(e, a); move(e, 'translate', from, [[a, a + .5, '0 0']]); return e; };
// A window comes from the right, and the next one pushes it out to the left.
const win = (name, a, b, cls = '') => {
  const w = make('win ' + cls); make('name abs', name, w);
  move(w, 'transform', 'translateX(1290px)', b < END ? [[a, a + .8, 'none'], [b, b + .8, 'translateX(-1290px)']] : [[a, a + .8, 'none']], MOVE);
  return w;
};
// Somebody types a line. The cover over the text moves away one letter at a time.
const type = (text, to, y, a, speed = 26, sign = '>') => {
  const p = make('prompt abs', '', to); p.style.top = y + 'px'; p.innerHTML = `<b>${sign} </b>`; p.append(text);
  const hide = make('hide abs', '', p);
  show(p, a - .5); move(hide, 'transform', 'none', [[a, a + text.length / speed, `translateX(${text.length}ch)`]], `steps(${text.length})`);
  return p;
};
// A yellow wall with large words, at the start and at the end of a film.
const wall = (html, a, b, small) => {
  const w = make('yellow'); w.style.zIndex = 6;
  const h = make('big abs', '', w, 'h1'); h.innerHTML = html; h.style.top = '150px';
  if (a) move(w, 'transform', 'translateX(1280px)', [[a, a + .9, 'none']], MOVE); else move(w, 'transform', 'none', [[b, b + .8, 'translateX(-1280px)']], MOVE);
  if (small) { const c = make('mono abs', small, w); c.style.cssText = 'left:66px;bottom:84px;font-size:32px;font-weight:600;background:var(--ink);color:#fff;padding:18px 24px 14px;border-radius:8px'; }
  return w;
};
const JOBS = ['Fix invoice rounding', 'Add a CSV export', 'Reword the help text', 'Delete an old column'];
const INK = ['#0b63ce', '#0a7a42', '#8a3fc0', '#c92f28'];   // the four colours on white paper
