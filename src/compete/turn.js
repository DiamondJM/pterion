// The head behind the lobby, turning from one approach to the next. data/turn.jpg is a sheet of
// frames of one camera move, rendered from the atlas with the bone of each approach taken out:
// from the entry page's profile in to the pterional, and from there round to the orbitozygomatic
// one way and the far lateral the other. It is drawn blurred, so the frames are small.

const W = 480, H = 300, ACROSS = 8;
const HUB = 10; // the pterional: every way goes through it
const STOPS = { profile: 0, pterional: HUB, orbitozygomatic: 24, 'far-lateral': 52 };
const MS = 55;  // for each frame passed, within limits
const still = matchMedia('(prefers-reduced-motion: reduce)');

const canvas = document.querySelector('#turn'), g = canvas.getContext('2d');
g.imageSmoothingEnabled = true;
g.imageSmoothingQuality = 'high';
const hasCanvasFilter = 'filter' in g;
if (hasCanvasFilter) {
  g.filter = 'blur(2.2px) saturate(1.12)';
  canvas.classList.add('canvas-blurred');
}
let sheet = null, at = STOPS.profile, frame = 0;

/** The frames from the hub out to frame i. */
function out(i) {
  if (i <= HUB) return Array.from({ length: HUB - i + 1 }, (_, k) => HUB - k);
  const first = i <= STOPS.orbitozygomatic ? HUB + 1 : STOPS.orbitozygomatic + 1;
  return [HUB, ...Array.from({ length: i - first + 1 }, (_, k) => first + k)];
}
function way(from, to) {
  const a = out(from).reverse(), b = out(to);
  // Leave out the stretch both have in common, down to where they part.
  while (a.length > 1 && b.length > 1 && a[a.length - 2] === b[1]) { a.pop(); b.shift(); }
  return [...a, ...b.slice(1)];
}

function draw(i, alpha) {
  if (alpha >= 1) {
    g.globalAlpha = 1;
    g.fillStyle = '#140f0d';
    g.fillRect(0, 0, W, H);
  }
  g.globalAlpha = alpha;
  g.drawImage(sheet, (i % ACROSS) * W, Math.floor(i / ACROSS) * H, W, H, 0, 0, W, H);
}

/** Turn the head to an approach: one of the operations, or 'profile'. */
export async function turnTo(name) {
  const to = STOPS[name], mine = ++frame;
  if (to === undefined) return;
  if (!sheet) {
    const img = new Image();
    img.src = 'data/turn.jpg';
    try { await img.decode(); } catch { return; } // the entry page's picture stays
    sheet = sheet || img;
    draw(at, 1);
    canvas.classList.add('on');
  }
  if (mine !== frame) return;
  const path = way(at, to), ms = Math.min(1900, Math.max(700, path.length * MS)), start = performance.now();
  if (still.matches || path.length < 2) { at = to; return draw(to, 1); }
  const step = (now) => {
    if (mine !== frame) return; // sent somewhere else on the way
    const t = Math.min(1, Math.max(0, (now - start) / ms)), e = t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2;
    const f = e * (path.length - 1), k = Math.min(path.length - 2, Math.floor(f));
    draw(path[k], 1);
    draw(path[k + 1], f - k);
    at = path[Math.round(f)];
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
