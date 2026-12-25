// The feedback form: opened by any .feedback-open button (the entry page, the end of the lobby,
// the bar under the head in Training). Messages go to the score service (server/worker.js) and
// are read by the owner on My Account (src/compete/owner.js). What was typed stays in the form
// until it has been sent, whether the form is closed or the sending fails.

import { SERVICE, LOCAL } from './compete/store.js';
import { browserLabel } from './compete/account.js';

const $ = (s) => document.querySelector(s);
const dialog = $('#feedback-dialog'), form = $('#feedback-form');
const message = $('#feedback-message'), contact = $('#feedback-contact');
const status = $('#feedback-status'), send = $('#feedback-send'), left = $('#feedback-left');
const ANSWER_IN = 20_000; // ms
const PAGE = { splash: 'entry', app: 'train', compete: 'compete' };
let sending = false;

function say(text) {
  status.textContent = text;
  if (text) status.scrollIntoView({ block: 'nearest' });
}
function room() {
  const n = message.maxLength - message.value.length;
  left.textContent = n > 1000 ? '' : `${n} characters left`;
}

for (const b of document.querySelectorAll('.feedback-open')) {
  b.addEventListener('click', () => {
    dialog.classList.remove('sent');
    if (!sending) say('');
    $('#feedback-browser').textContent = browserLabel();
    dialog.showModal();
    message.focus();
  });
}
$('#feedback-cancel').addEventListener('click', () => dialog.close());
$('#feedback-done').addEventListener('click', () => dialog.close());
message.addEventListener('input', room);
// The simulator's one-key shortcuts listen on the window: not while someone is in the form.
dialog.addEventListener('keydown', (e) => e.stopPropagation());

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (sending) return;
  const text = message.value.trim();
  if (!text) { message.focus(); return say('Write a message first.'); }
  if (!SERVICE) return say(`Not sent: ${LOCAL ? 'this is a copy of Pterion on your own computer' : 'this copy of Pterion has no service to send it to'}. What you typed is still here.`);
  sending = send.disabled = true;
  message.readOnly = contact.readOnly = true;
  send.textContent = 'Sending…';
  say('');
  try {
    const res = await fetch(`${SERVICE}/feedback`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'omit',
      signal: AbortSignal.timeout ? AbortSignal.timeout(ANSWER_IN) : undefined,
      body: JSON.stringify({ message: text, contact: contact.value.trim(), website: form.elements.website.value, page: PAGE[document.body.dataset.screen], browser: browserLabel() }),
    });
    if (!res.ok) {
      const why = res.status < 500 && res.status !== 404 && (await res.json().catch(() => ({}))).error;
      say(`Not sent: ${why || 'the service is not working just now'}. What you typed is still here.`);
      form.elements.website.value = ''; // the hidden field: if the browser filled it in, the next try goes through
      return;
    }
    message.value = '';
    room();
    dialog.classList.add('sent');
    if (dialog.open) $('#feedback-done').focus();
  } catch (err) {
    say(err.name === 'TimeoutError'
      ? 'The service did not answer, so your message was probably not sent. What you typed is still here.'
      : 'Not sent: the service could not be reached. What you typed is still here, so you can try again.');
  } finally {
    sending = send.disabled = message.readOnly = contact.readOnly = false;
    send.textContent = 'Send';
  }
});
