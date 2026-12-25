// Counts that the site was opened: one more for today, at the score service (server/worker.js).
// Nothing about the visitor is sent or kept, there or here, so someone who comes twice counts
// twice. A reload does not count, nor does a copy of the site on localhost.

import { SERVICE } from './compete/store.js';

function count() {
  const how = performance.getEntriesByType('navigation')[0]?.type;
  if (how === 'reload' || how === 'back_forward') return;
  // no-cors: the answer is not needed, and it spares the service a second request.
  fetch(`${SERVICE}/views`, { method: 'POST', mode: 'no-cors', credentials: 'omit', keepalive: true }).catch(() => { /* not counted, then */ });
}
if (SERVICE) {
  // A page the browser got ready ahead of time counts once somebody looks at it.
  if (document.prerendering) document.addEventListener('prerenderingchange', count, { once: true });
  else count();
}
