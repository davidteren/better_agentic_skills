// Theme toggle. Default: the system setting. After a click: the viewer's choice.
(function () {
  var root = document.documentElement, btn = document.getElementById('theme'), label = document.getElementById('theme-label');
  function current() { return root.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'); }
  function paint() { label.textContent = current() === 'dark' ? 'Dark' : 'Light'; btn.setAttribute('aria-label', 'Colour theme: ' + label.textContent + '. Switch'); }
  btn.addEventListener('click', function () {
    var next = current() === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('theme', next); } catch (e) {}
    paint();
  });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', paint);
  paint();
})();

// The promo and the silent films play one time when they come into view. The promo tries to start with sound. Most browsers
// block sound before a click on the site, and then it starts muted, with a button that starts it again with sound.
// The longer film waits for its play button. All of them stay still for a viewer who asks for less motion.
(function () {
  var button = document.getElementById('sound');
  if (button) button.addEventListener('click', function () {
    var film = document.querySelector('.film video[data-sound]');
    film.muted = false; film.currentTime = 0; film.play();
  });
})();
document.querySelectorAll('.film video[data-sound], .film video[muted]').forEach(function (film) {
  if (!('IntersectionObserver' in window) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var seen = new IntersectionObserver(function (e) {
    if (!e[0].isIntersecting) return;
    seen.disconnect();
    if (!film.paused) return;   // the viewer started it first
    film.play().catch(function (error) {
      if (error.name !== 'NotAllowedError' || film.muted) return;   // the controls are there
      film.muted = true;
      film.play().catch(function () {});
    });
  }, { threshold: 0.5 });
  seen.observe(film);
});
