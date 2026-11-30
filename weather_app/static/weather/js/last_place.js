// The Meteogram nav link opens the last place viewed in this browser (nothing is
// stored on the server); without one it stays pointed at the home page to pick one.
(function () {
  'use strict';

  const link = document.getElementById('navMeteogram');
  if (!link) {
    return;
  }
  try {
    const saved = JSON.parse(
      window.localStorage.getItem('weather:lastPlace') || 'null'
    );
    if (
      !saved ||
      typeof saved.path !== 'string' ||
      !saved.path.startsWith('/weather/')
    ) {
      return;
    }
    const [path, query] = saved.path.split('?');
    link.href = `${path}meteogram/${query ? `?${query}` : ''}`;
    link.title = `Meteogram for ${saved.name || 'the last place'}`;
  } catch (err) {
    // Storage unavailable or malformed: keep the link to the home page.
  }
})();
