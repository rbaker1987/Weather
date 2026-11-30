// The Meteogram nav link opens the meteogram of the last place viewed in this browser
// (nothing is stored on the server); without one it stays pointed at the meteogram start
// page, where a place is picked. That page also offers the last place as a shortcut.
(function () {
  'use strict';

  const link = document.getElementById('navMeteogram');
  const shortcut = document.getElementById('lastPlaceMeteogram');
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
    const meteogram = `${path}meteogram/${query ? `?${query}` : ''}`;
    if (link) {
      link.href = meteogram;
      link.title = `Meteogram for ${saved.name || 'the last place'}`;
    }
    if (shortcut) {
      const anchor = shortcut.querySelector('a');
      anchor.href = meteogram;
      anchor.textContent = saved.name || 'the last place';
      shortcut.classList.remove('d-none');
    }
  } catch (err) {
    // Storage unavailable or malformed: keep the link to the start page.
  }
})();
