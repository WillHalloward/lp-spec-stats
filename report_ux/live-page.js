// Runs inside a live page. The window around it cannot look in (the page is
// sandboxed), so it asks where the reader is and hands that to the next version.
(() => {
  const headings = () => [...document.querySelectorAll('section,h2')].filter(h => h.offsetParent);  // not in a closed tab
  addEventListener('message', e => {
    if (e.source !== parent || !e.data) return;
    if (e.data.ask === 'place') {
      const heads = headings(), i = heads.findLastIndex(h => h.getBoundingClientRect().top <= 1);
      parent.postMessage({place: {
        hash: location.hash, i, off: i < 0 ? -scrollY : heads[i].getBoundingClientRect().top,
        open: [...document.querySelectorAll('details')].map(d => d.open),
      }}, '*');
    } else if (e.data.place) {
      const was = e.data.place, heads = headings();
      document.querySelectorAll('details').forEach((d, i) => { if (was.open[i]) d.open = true; });
      if (was.i < heads.length) scrollTo(0, was.i < 0 ? -was.off : scrollY + heads[was.i].getBoundingClientRect().top - was.off);
      parent.postMessage({placed: true}, '*');
    }
  });
})();
