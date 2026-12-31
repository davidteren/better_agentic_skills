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

// A film with data-auto plays one time, when half of it is in view. It tries to start with sound. Most browsers block sound
// before a click on the site, and then it starts muted, with a button that starts it again with sound. Only one film plays
// at a time, and a film that plays with sound is not stopped by a scroll. The longest film waits for its play button. All films stay still for a viewer who asks for less motion.
(function () {
  var films = document.querySelectorAll('.film video');
  films.forEach(function (film) {
    film.addEventListener('play', function () { films.forEach(function (other) { if (other !== film) other.pause(); }); });
    var button = film.parentNode.querySelector('.sound');
    if (button) button.addEventListener('click', function () { film.muted = false; film.currentTime = 0; film.play().catch(function () {}); });
    if (!film.hasAttribute('data-auto') || !('IntersectionObserver' in window) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var seen = new IntersectionObserver(function (entries) {
      if (entries[entries.length - 1].intersectionRatio < 0.5) return;   // the first call comes at any size
      if (Array.from(films).some(function (other) { return other !== film && !other.paused && !other.muted; })) return;   // somebody listens to another film
      seen.disconnect();
      if (!film.paused) return;   // the viewer started it first
      film.play().catch(function (error) {
        if (error.name !== 'NotAllowedError') return;   // the controls are there
        film.muted = true;
        film.play().catch(function () {});
      });
    }, { threshold: 0.5 });
    seen.observe(film);
  });
})();
