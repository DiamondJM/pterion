// Site-wide GitHub account session and scoped agent run tokens.
//
// User identity stays with GitHub; GitHub OAuth access tokens remain on the server and never enter
// browser storage. Human runs authenticate via same-origin HttpOnly session cookie + X-CSRF-Token;
// isolated agent browsers authenticate via a short-lived scoped bearer token minted while signed in.
//
// While the OAuth backend (/api/session, /auth/github) is not yet deployed on the current host,
// signing in opens an interactive preview dialog backed by sessionStorage so the complete site-wide
// GitHub sign-in UX can be exercised end-to-end. Once /api/session responds with connected: true,
// real GitHub OAuth takes over automatically.

import { AUTH } from '../config.js';

const LOGIN_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/;
const PREVIEW_KEY = 'pterion-preview-auth';
const GITHUB_SVG = '<svg class="gh-mark" viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>';

/** Validated GitHub profile URL for a login, or null if invalid. */
export function githubProfileUrl(login) {
  if (typeof login !== 'string') return null;
  const clean = login.trim().replace(/^@/, '');
  if (!LOGIN_RE.test(clean)) return null;
  return `https://github.com/${encodeURIComponent(clean)}`;
}

/** Validated HTTPS avatar URL (or GitHub's public avatar endpoint for a verified login). */
export function safeAvatarUrl(rawUrl, login) {
  if (typeof rawUrl === 'string' && rawUrl) {
    try {
      const u = new URL(rawUrl);
      if (u.protocol === 'https:') return u.href;
    } catch { /* fall through */ }
  }
  const clean = typeof login === 'string' ? login.trim().replace(/^@/, '') : '';
  return LOGIN_RE.test(clean) ? `https://github.com/${encodeURIComponent(clean)}.png?size=64` : null;
}

/** Build a small circular GitHub avatar <img> (or initials fallback if unavailable). */
export function avatarEl(login, avatarUrl, size = 20) {
  const src = safeAvatarUrl(avatarUrl, login);
  if (src) {
    const img = document.createElement('img');
    img.className = 'account-avatar';
    img.src = src;
    img.alt = '';
    img.width = size;
    img.height = size;
    img.loading = 'lazy';
    img.referrerPolicy = 'no-referrer';
    return img;
  }
  const span = document.createElement('span');
  span.className = 'account-avatar account-avatar-fallback';
  span.setAttribute('aria-hidden', 'true');
  span.textContent = (String(login || '?').trim()[0] || '?').toUpperCase();
  return span;
}

/** Build a clickable external GitHub profile link matching hodge.computer's style. */
export function githubLink(login, { label, avatar, avatarSize = 18, className = 'gh-link' } = {}) {
  const clean = typeof login === 'string' ? login.trim().replace(/^@/, '') : '';
  const href = githubProfileUrl(clean);
  if (!href) {
    const span = document.createElement('span');
    span.textContent = label || clean || 'unknown';
    return span;
  }
  const a = document.createElement('a');
  a.className = className;
  a.href = href;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  if (avatar !== false) a.append(avatarEl(clean, typeof avatar === 'string' ? avatar : null, avatarSize));
  const text = document.createElement('span');
  text.className = 'gh-link-label';
  text.textContent = label || `@${clean}`;
  const arrow = document.createElement('span');
  arrow.className = 'gh-link-arrow';
  arrow.setAttribute('aria-hidden', 'true');
  arrow.textContent = '↗';
  a.append(text, arrow);
  return a;
}

function makePreviewSession(rawLogin) {
  const login = typeof rawLogin === 'string' ? rawLogin.trim().replace(/^@/, '') : '';
  if (!LOGIN_RE.test(login)) return null;
  return {
    connected: false,
    preview: true,
    csrf: 'preview-session-csrf',
    user: {
      id: 0,
      login,
      name: login,
      avatar: `https://github.com/${encodeURIComponent(login)}.png?size=64`,
      url: `https://github.com/${encodeURIComponent(login)}`,
    },
  };
}

function readStoredPreview() {
  const fromQuery = new URLSearchParams(location.search).get('mockAuth');
  if (fromQuery) {
    const s = makePreviewSession(fromQuery);
    if (s) {
      try { sessionStorage.setItem(PREVIEW_KEY, s.user.login); } catch { /* private window */ }
      return s;
    }
  }
  try {
    const saved = sessionStorage.getItem(PREVIEW_KEY);
    return saved ? makePreviewSession(saved) : null;
  } catch {
    return null;
  }
}

let session = null;
let connected = false;
let isPreview = false;
const listeners = new Set();

function notify() {
  const detail = { user: session?.user || null, connected, preview: isPreview };
  for (const fn of listeners) {
    try { fn(detail); } catch (err) { console.error(err); }
  }
  document.dispatchEvent(new CustomEvent('pterion-session-change', { detail }));
}

export async function refresh() {
  try {
    const res = await fetch(`${AUTH}/api/session`, { credentials: 'same-origin', cache: 'no-store' });
    if (!res.ok) throw new Error('unavailable');
    const data = await res.json();
    if (data && typeof data === 'object' && 'connected' in data) {
      connected = data.connected === true;
      session = data.user ? data : null;
      isPreview = false;
      renderControls();
      notify();
      return session?.user || null;
    }
  } catch { /* backend OAuth endpoints not deployed yet; fall back to preview auth */ }

  connected = false;
  const preview = readStoredPreview();
  session = preview;
  isPreview = !!preview;
  renderControls();
  notify();
  return session?.user || null;
}

export function signInPreview(rawLogin) {
  const next = makePreviewSession(rawLogin);
  if (!next) throw new Error('Enter a valid GitHub username (letters, digits, or single hyphens).');
  try { sessionStorage.setItem(PREVIEW_KEY, next.user.login); } catch { /* private window */ }
  session = next;
  isPreview = true;
  renderControls();
  notify();
  return next.user;
}

const mockDialog = document.getElementById('github-auth-dialog');
const mockForm = document.getElementById('github-auth-form');
const mockInput = document.getElementById('github-auth-login');
const mockError = document.getElementById('github-auth-error');

function openPreviewSignInDialog() {
  if (!mockDialog || typeof mockDialog.showModal !== 'function') return false;
  if (mockError) { mockError.textContent = ''; mockError.hidden = true; }
  if (mockInput) mockInput.value = '';
  mockDialog.showModal();
  mockInput?.focus();
  return true;
}

if (mockDialog) {
  document.getElementById('github-auth-close')?.addEventListener('click', () => mockDialog.close());
  document.getElementById('github-auth-cancel')?.addEventListener('click', () => mockDialog.close());
  mockDialog.addEventListener('click', (e) => { if (e.target === mockDialog) mockDialog.close(); });
  mockForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    try {
      signInPreview(mockInput?.value || '');
      mockDialog.close();
    } catch (err) {
      if (mockError) { mockError.textContent = err.message; mockError.hidden = false; }
      mockInput?.focus();
    }
  });
}

export function signIn(onUnavailable) {
  if (connected) {
    const target = new URL(`${AUTH}/auth/github`, location.href);
    target.searchParams.set('returnTo', `/${location.hash || '#compete'}`);
    location.assign(target.href);
    return true;
  }
  if (openPreviewSignInDialog()) return true;
  if (onUnavailable) onUnavailable('GitHub sign-in is not connected yet on this host.');
  return false;
}

export async function signOut() {
  if (isPreview || !connected) {
    try { sessionStorage.removeItem(PREVIEW_KEY); } catch { /* private window */ }
    const url = new URL(location.href);
    if (url.searchParams.has('mockAuth')) {
      url.searchParams.delete('mockAuth');
      history.replaceState(null, '', url.href);
    }
    session = null;
    isPreview = false;
    renderControls();
    notify();
    return;
  }
  const res = await fetch(`${AUTH}/api/sign-out`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session?.csrf || '' },
    body: '{}',
  });
  if (!res.ok) throw new Error('Could not sign out.');
  session = null;
  renderControls();
  await refresh();
}

/**
 * Mint a short-lived, scoped bearer token so an AI agent running in an isolated browser can submit
 * runs attributed to `agent of @<login>` without touching the user's GitHub credentials or session.
 */
export async function mintAgentToken(surgery) {
  if (!session?.user) throw new Error('Sign in with GitHub first.');
  if (isPreview || !connected) {
    const rand = Array.from(crypto.getRandomValues(new Uint8Array(18)), (b) => b.toString(16).padStart(2, '0')).join('');
    return {
      id: `preview-${rand.slice(0, 8)}`,
      token: `ptr_preview_${rand}`,
      surgery,
      preview: true,
      expiresAt: new Date(Date.now() + 2 * 3600 * 1000).toISOString(),
    };
  }
  const res = await fetch(`${AUTH}/api/agent-tokens`, {
    method: 'POST',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf || '' },
    body: JSON.stringify({ surgery }),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data?.token) {
    throw new Error(data?.error || 'Could not generate an agent run token.');
  }
  return data;
}

/** Revoke all active agent run tokens owned by the current signed-in user. */
export async function revokeAgentTokens() {
  if (!session?.user) return;
  if (isPreview || !connected) return;
  const res = await fetch(`${AUTH}/api/agent-tokens`, {
    method: 'DELETE',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf || '' },
    body: '{}',
  });
  if (!res.ok) throw new Error('Could not revoke agent tokens.');
}

// ---------------------------------------------------------------- site-wide account menus

const mounts = [];

function mountButton(button) {
  const wrap = button.parentElement;
  const panel = document.createElement('div');
  panel.className = 'account-menu';
  panel.hidden = true;

  const identity = document.createElement('span');
  identity.className = 'account-identity';

  const modeNote = document.createElement('span');
  modeNote.className = 'account-mode-badge';
  modeNote.textContent = 'Preview sign-in · OAuth backend pending';
  modeNote.hidden = true;

  const profile = document.createElement('a');
  profile.textContent = 'GitHub profile ↗';
  profile.target = '_blank';
  profile.rel = 'noopener noreferrer';

  const revoke = document.createElement('button');
  revoke.type = 'button';
  revoke.textContent = 'Revoke agent tokens';

  const logout = document.createElement('button');
  logout.type = 'button';
  logout.textContent = 'Sign out';

  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  status.hidden = true;

  panel.append(identity, modeNote, profile, revoke, logout, status);
  wrap.append(panel);

  const feedback = (text) => {
    status.textContent = text;
    status.hidden = false;
    panel.hidden = false;
    button.setAttribute('aria-expanded', 'true');
  };

  button.addEventListener('click', () => {
    if (session?.user) {
      panel.hidden = !panel.hidden;
      status.hidden = true;
      button.setAttribute('aria-expanded', String(!panel.hidden));
      return;
    }
    signIn(feedback);
  });

  revoke.addEventListener('click', async () => {
    revoke.disabled = true;
    try {
      await revokeAgentTokens();
      feedback(isPreview ? 'Preview agent tokens cleared.' : 'Active agent tokens revoked.');
      document.dispatchEvent(new CustomEvent('pterion-tokens-revoked'));
    } catch (err) {
      feedback(err.message || 'Could not revoke tokens.');
    } finally {
      revoke.disabled = false;
    }
  });

  logout.addEventListener('click', async () => {
    logout.disabled = true;
    try {
      await signOut();
      button.focus();
    } catch {
      feedback('Could not sign out. Please try again.');
    } finally {
      logout.disabled = false;
    }
  });

  document.addEventListener('click', (e) => {
    if (!panel.contains(e.target) && !button.contains(e.target)) {
      panel.hidden = true;
      button.setAttribute('aria-expanded', 'false');
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !panel.hidden) {
      panel.hidden = true;
      button.setAttribute('aria-expanded', 'false');
      button.focus();
    }
  });

  mounts.push({ button, panel, identity, modeNote, profile, revoke, logout, status });
}

function renderControls() {
  const user = session?.user || null;
  for (const m of mounts) {
    m.button.replaceChildren();
    m.button.setAttribute('aria-expanded', 'false');
    m.panel.hidden = true;
    m.status.hidden = true;
    if (user) {
      m.button.append(avatarEl(user.login, user.avatar, 18));
      const label = document.createElement('span');
      label.className = 'account-handle-text';
      label.textContent = `@${user.login}`;
      m.button.append(label);
      m.button.setAttribute('aria-label', `GitHub account: @${user.login}`);
      m.button.setAttribute('title', `@${user.login} (GitHub)`);
      m.button.setAttribute('aria-haspopup', 'true');
      m.identity.textContent = user.name && user.name !== user.login ? `${user.name} (@${user.login})` : `@${user.login}`;
      m.modeNote.hidden = !isPreview;
      const href = githubProfileUrl(user.login);
      if (href) {
        m.profile.href = href;
        m.profile.hidden = false;
      } else {
        m.profile.removeAttribute('href');
        m.profile.hidden = true;
      }
      m.revoke.hidden = false;
      m.logout.hidden = false;
    } else {
      const iconWrap = document.createElement('span');
      iconWrap.className = 'account-icon';
      iconWrap.innerHTML = GITHUB_SVG;
      const label = document.createElement('span');
      label.className = 'account-signin-text';
      const full = document.createElement('span');
      full.className = 'account-label-full';
      full.textContent = ' with GitHub';
      label.append('Sign in', full);
      const arrow = document.createElement('span');
      arrow.className = 'account-arrow';
      arrow.setAttribute('aria-hidden', 'true');
      arrow.textContent = '↗';
      m.button.append(iconWrap, label, arrow);
      m.button.setAttribute('aria-label', 'Sign in with GitHub');
      m.button.setAttribute('title', 'Sign in with GitHub');
      m.button.removeAttribute('aria-haspopup');
      m.identity.textContent = '';
      m.modeNote.hidden = true;
      m.profile.hidden = true;
      m.revoke.hidden = true;
      m.logout.hidden = true;
    }
  }
}

for (const btn of document.querySelectorAll('[data-github-signin]')) mountButton(btn);

export const account = {
  get user() { return session?.user || null; },
  get csrf() { return session?.csrf || ''; },
  get connected() { return connected; },
  get isPreview() { return isPreview; },
  refresh,
  signIn,
  signInPreview,
  signOut,
  mintAgentToken,
  revokeAgentTokens,
  onChange(fn) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  ready: refresh(),
};

window.PterionAccount = account;
