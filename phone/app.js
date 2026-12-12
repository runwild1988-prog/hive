// Hive on a phone. Plain script, no libraries. Everything shown comes from /api on the owner's own computer, and all
// text is placed as text (never as HTML), so a message cannot change this page.
'use strict';
const $ = id => document.getElementById(id);
const views = ['pair', 'home', 'chat'];
let state = null, room = null, shown = [], stateTimer = 0, chatTimer = 0, sending = false, pendingRequest = '';
let stateMark = '', roomMark = '', bubbles = new Map();

function show(view) {
  for (const v of views) $(v).hidden = v !== view;
  if (view !== 'chat') { stopVoice(true); clearInterval(chatTimer); room = null; }
  if (view === 'pair') { clearInterval(stateTimer); $('code').focus(); }
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// One request to Hive on the computer. A phone that is not paired (or no longer) goes to the pairing page.
// A change carries either a small JSON object or, for a spoken note, the recording itself.
async function ask(path, body) {
  let reply;
  const recording = body instanceof Blob;
  try {
    reply = await fetch(path, body === undefined ? {credentials: 'same-origin'} : {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': recording ? body.type || 'application/octet-stream' : 'application/json', 'X-Hive': '1'},
      body: recording ? body : JSON.stringify(body)});
  } catch (e) {
    throw new Error('Cannot reach Hive on your computer. Is the computer on and connected?');
  }
  let value = {};
  try { value = await reply.json(); } catch (e) { /* an empty or broken answer is handled below */ }
  if (reply.status === 401) { show('pair'); throw new Error(value.error || 'Pair this phone first.'); }
  if (!reply.ok) throw new Error(value.error || 'Hive on the computer could not do that. Try again.');
  // An answer the phone looks at again and again carries a mark; sending it back next time gets "same" instead of
  // the whole answer when nothing changed.
  const mark = reply.headers.get('X-Hive-Mark');
  if (mark) Object.defineProperty(value, 'mark', {value: mark});
  return value;
}
const have = mark => mark ? 'have=' + encodeURIComponent(mark) : '';

function ago(iso) {
  if (!iso) return '';
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  if (seconds < 60) return 'now';
  if (seconds < 3600) return Math.floor(seconds / 60) + 'm';
  if (seconds < 86400) return Math.floor(seconds / 3600) + 'h';
  return Math.floor(seconds / 86400) + 'd';
}
function clock(iso) {
  const d = new Date(iso), today = new Date().toDateString() === d.toDateString();
  return (today ? '' : d.toLocaleDateString(undefined, {month: 'short', day: 'numeric'}) + ' ') + d.toLocaleTimeString(undefined, {hour: '2-digit', minute: '2-digit'});
}

// ── Pairing ─────────────────────────────────────────────────────────────────────────────────────
$('pairForm').addEventListener('submit', async event => {
  event.preventDefault();
  const button = $('pairGo'), problem = $('pairProblem');
  button.disabled = true; problem.hidden = true;
  try {
    await ask('api/pair', {code: $('code').value, name: $('phoneName').value});
    $('code').value = '';
    await start();
  } catch (e) {
    problem.textContent = e.message; problem.hidden = false;
  }
  button.disabled = false;
});

// ── Home ────────────────────────────────────────────────────────────────────────────────────────
async function loadState() {
  try {
    const got = await ask('api/state' + (state && stateMark ? '?' + have(stateMark) : ''));
    $('offline').hidden = true;
    if (got.same) { renderHome(); if (room) seen(); return true; }      // nothing changed: only the "3m ago" labels move on
    state = got; stateMark = got.mark || '';
  } catch (e) {
    if (!$('pair').hidden) return false;
    $('offline').textContent = e.message; $('offline').hidden = false;
    return false;
  }
  renderHome();
  $('mic').hidden = !state.voice;
  if (room) { renderRoomHead(); seen(); }
  return true;
}

function renderHome() {
  $('owner').textContent = state.owner ? state.owner + "'s collective" : '';
  $('phoneLine').textContent = 'Paired as "' + state.phone + '". Signing out removes this phone; pair it again with a new code.';
  const needs = $('needs'); needs.replaceChildren();
  for (const n of state.needs) {
    const card = make('div', 'card' + (n.level === 'problem' ? ' problem' : ''));
    card.append(make('b', '', n.title), make('p', 'quiet', n.detail));
    if (n.desk) card.append(make('p', 'quiet', 'This one is done on the computer: open Hive there.'));
    needs.append(card);
  }
  $('needsBlock').hidden = !state.needs.length;
  const list = $('rooms'); list.replaceChildren();
  let unread = 0;
  for (const r of state.rooms) {
    unread += r.unread;
    const card = make('button', 'card'), top = make('div', 'top');
    top.append(make('b', 'grow', r.name));
    if (r.unread) top.append(make('span', 'badge', String(r.unread)));
    if (r.last) top.append(make('span', 'quiet', ago(r.last)));
    card.append(top, make('p', 'quiet', r.status));
    card.addEventListener('click', () => openRoom(r.id, true));
    list.append(card);
  }
  $('noRooms').hidden = state.rooms.length > 0;
  document.title = (unread ? '(' + unread + ') ' : '') + 'Hive';
}

$('menu').addEventListener('click', () => { $('options').hidden = !$('options').hidden; if (!$('options').hidden) $('options').scrollIntoView(); });
$('signOut').addEventListener('click', async () => {
  if (!confirm('Sign this phone out of Hive?')) return;
  try { await ask('api/signout', {}); } catch (e) { /* signed out or unreachable: show pairing either way */ }
  $('options').hidden = true; show('pair');
});

// ── Chat ────────────────────────────────────────────────────────────────────────────────────────
const current = () => state && state.rooms.find(r => r.id === room);

function renderRoomHead() {
  const r = current();
  if (!r) return;
  $('roomName').textContent = r.name;
  $('roomLine').textContent = r.status + (r.members.length ? ' · ' + r.members.map(m => m.split(' · ')[0]).join(', ') : '');
  const box = $('issues'); box.replaceChildren();
  for (const issue of r.issues) {
    const held = issue.state === 'queued';
    const card = make('div', 'card problem');
    card.append(make('b', '', '#' + issue.mid + ' to ' + issue.target.split(' · ')[0] + (held ? ' is waiting' : ' may not have arrived')),
                make('p', 'quiet', issue.detail || 'No answer or receipt came back.'));
    const actions = make('div', 'actions');
    if (held) card.append(make('p', 'quiet', 'It is sent by itself once that is done on the computer.'));
    else {
      const retry = make('button', '', 'Send again');
      retry.addEventListener('click', () => review('retry', issue, 'Send request #' + issue.mid + ' again? If it did arrive the first time, the assistant gets it twice.'));
      actions.append(retry);
    }
    const dismiss = make('button', '', 'Dismiss');
    dismiss.addEventListener('click', () => review('dismiss', issue, 'Dismiss request #' + issue.mid + '? It stays in the chat; it is only taken off this list.'));
    actions.append(dismiss); card.append(actions); box.append(card);
  }
}

async function review(action, issue, question) {
  if (!confirm(question)) return;
  try { await ask('api/' + action, {room: room, ticket: issue.ticket}); }
  catch (e) { alert(e.message); }
  await loadState();
}

function bubble(m) {
  const note = m.kind !== 'message';
  const node = make('div', 'msg' + (note ? ' note' : m.name === state.owner ? ' mine' : ''));
  if (note) { node.textContent = m.name.split(' · ')[0] + ': ' + m.body; return node; }
  const who = make('div', 'who', m.name.split(' · ')[0]);
  who.append(make('span', 'when', clock(m.created)));
  node.append(who, make('div', 'body', m.body));
  for (const f of m.files) {
    const address = 'api/file?room=' + encodeURIComponent(room) + '&mid=' + m.id + '&n=' + f.n;
    if (f.image) { const img = make('img'); img.src = address; img.alt = f.name; img.loading = 'lazy'; node.append(img); }
    else { const a = make('a', '', '⬇ ' + f.name + ' (' + Math.max(1, Math.round(f.size / 1024)) + ' KB)'); a.href = address; a.download = f.name; node.append(a); }
  }
  if (m.name === state.owner && m.readBy.length) node.append(make('div', 'read', 'Read by ' + m.readBy.map(n => n.split(' · ')[0]).join(', ')));
  return node;
}

// A message already on the page keeps its bubble: building it again would fetch its pictures from the computer again.
function renderMessages(stick) {
  const kept = new Map();
  for (const m of shown) {
    const sig = JSON.stringify([m.name, m.body, m.created, m.kind, m.readBy, m.files]), old = bubbles.get(m.id);
    kept.set(m.id, old && old.sig === sig ? old : {sig: sig, node: bubble(m)});
  }
  bubbles = kept;
  const list = $('list'); list.replaceChildren(...shown.map(m => kept.get(m.id).node));
  $('empty').hidden = shown.length > 0;
  $('older').hidden = !(shown.length && shown[0].id > 1 && shown.length >= 30);
  if (stick) $('thread').scrollTop = $('thread').scrollHeight;
}

async function loadMessages(first) {
  if (!room) return;
  const asked = room, thread = $('thread');
  let got;
  try {
    const answer = await ask('api/room?id=' + encodeURIComponent(asked) + (!first && roomMark ? '&' + have(roomMark) : ''));
    if (room !== asked) return;
    if (answer.same) return;              // nothing changed since the last look
    got = answer.messages; roomMark = answer.mark || '';
  } catch (e) { return; }
  if (room !== asked) return;
  const atBottom = first || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
  const fresh = !shown.length || !got.length || got[got.length - 1].id !== shown[shown.length - 1].id || got.some((m, i) => { const old = shown.find(s => s.id === m.id); return old && old.readBy.length !== m.readBy.length; });
  if (!fresh && !first) return;
  // Keep earlier pages the person already loaded.
  const earliest = got.length ? got[0].id : Infinity;
  shown = shown.filter(m => m.id < earliest).concat(got);
  renderMessages(atBottom);
  await seen();
}

// What is on the screen in an open chat counts as read. The list of projects and the chat are fetched separately, so
// this is checked after either: a message can reach the chat before the project list knows it is unread.
let marking = false;
async function seen() {
  const r = current(), asked = room;
  if (marking || !r || !r.unread || !shown.length || document.visibilityState !== 'visible') return;
  marking = true;
  try { await ask('api/read', {room: asked}); r.unread = 0; } catch (e) { /* stays unread */ }
  marking = false;
}

$('older').addEventListener('click', async () => {
  if (!shown.length) return;
  const thread = $('thread'), height = thread.scrollHeight;
  try {
    const more = (await ask('api/room?id=' + encodeURIComponent(room) + '&before=' + shown[0].id)).messages;
    shown = more.concat(shown); renderMessages(false);
    if (!more.length) $('older').hidden = true;
    thread.scrollTop = thread.scrollHeight - height;
  } catch (e) { alert(e.message); }
});

function openRoom(id, remember) {
  stopVoice(true);
  room = id; shown = []; pendingRequest = ''; roomMark = ''; bubbles = new Map();
  $('list').replaceChildren(); $('empty').hidden = true; $('sendProblem').hidden = true;
  $('text').value = localStorage.getItem('hive-draft-' + id) || ''; grow();
  show('chat'); room = id; renderRoomHead(); renderTray();
  if (remember) history.pushState({room: id}, '');
  loadMessages(true);
  clearInterval(chatTimer); chatTimer = setInterval(() => { if (document.visibilityState === 'visible') loadMessages(false); }, 4000);
}
function goHome() { show('home'); loadState(); }
$('back').addEventListener('click', () => history.state && history.state.room ? history.back() : goHome());
window.addEventListener('popstate', event => event.state && event.state.room && state ? openRoom(event.state.room, false) : goHome());

// ── Pictures ────────────────────────────────────────────────────────────────────────────────────
// A picture goes to the computer as soon as it is chosen or pasted, and waits there until its message is sent. Each
// one shows where it stands: uploading, ready (on the computer, not sent yet), or not uploaded.
const PLAIN = ['image/jpeg', 'image/png', 'image/gif', 'image/webp'];
const drafts = {};
let tileKey = 0;
function tell(message) { const problem = $('sendProblem'); problem.textContent = message; problem.hidden = !message; }
function count(n) { return n + (n === 1 ? ' picture' : ' pictures'); }

function pictures(id) {
  id = id || room;
  if (!drafts[id]) {       // ones that were ready before the page was closed are still waiting on the computer
    let kept = [];
    try { kept = JSON.parse(localStorage.getItem('hive-pictures-' + id) || '[]'); } catch (e) { /* start empty */ }
    drafts[id] = (Array.isArray(kept) ? kept : []).filter(p => p && /^[0-9a-f]{16}$/.test(p.id))
      .map(p => ({key: ++tileKey, id: p.id, name: String(p.name || 'picture'), state: 'ready', url: 'api/waiting?id=' + p.id}));
  }
  return drafts[id];
}
function remember(id) {
  const ready = (drafts[id] || []).filter(p => p.state === 'ready').map(p => ({id: p.id, name: p.name}));
  if (ready.length) localStorage.setItem('hive-pictures-' + id, JSON.stringify(ready)); else localStorage.removeItem('hive-pictures-' + id);
}

function renderTray() {
  const mine = room ? pictures() : [], tray = $('tray'), line = $('trayLine');
  tray.replaceChildren();
  for (const p of mine) {
    const tile = make('div', 'tile ' + p.state), img = make('img'), x = make('button', 'x', '✕');
    img.src = p.url; img.alt = p.name;
    // A waiting picture the computer no longer has (a day went by) is taken off, not shown as ready.
    img.addEventListener('error', () => { if (p.state === 'ready' && !p.url.startsWith('blob:')) drop(p); });
    p.label = make('span', 'state', p.state === 'uploading' ? (p.percent ? p.percent + '%' : 'Uploading') : p.state === 'ready' ? '✓ Ready' : 'Tap to retry');
    x.type = 'button'; x.setAttribute('aria-label', 'Remove ' + p.name);
    x.addEventListener('click', event => { event.stopPropagation(); drop(p); });
    if (p.state === 'failed') tile.addEventListener('click', () => upload(p, room));
    tile.append(img, p.label, x); tray.append(tile);
  }
  const up = mine.filter(p => p.state === 'uploading').length, bad = mine.filter(p => p.state === 'failed'), ok = mine.length - up - bad.length;
  line.textContent = up ? 'Uploading ' + count(up) + ' to your computer…'
    : bad.length ? count(bad.length) + ' did not upload: ' + (bad[0].error || 'no answer.') + ' Tap it to try again, or remove it.'
    : count(ok) + ' ready, not sent yet. ' + (ok === 1 ? 'It goes' : 'They go') + ' with your message when you press Send.';
  tray.hidden = line.hidden = !mine.length;
}

// A picture the chat can show goes as it is. A very large one, or a kind it cannot show (an iPhone's HEIC), is
// redrawn as a JPEG no longer than 3000 points on its long side.
async function prepare(file) {
  if (PLAIN.includes(file.type) && (file.size <= 6e6 || file.type === 'image/gif')) {
    if (file.size > 20 * 1024 * 1024) throw new Error('That picture is too large to send from the phone.');
    return file;
  }
  const address = URL.createObjectURL(file), img = new Image();
  try {
    img.src = address; await img.decode();
    const scale = Math.min(1, 3000 / Math.max(img.naturalWidth, img.naturalHeight)), canvas = document.createElement('canvas');
    canvas.width = Math.round(img.naturalWidth * scale); canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
    const drawn = await new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.88));
    if (!drawn) throw new Error('not drawn');
    return drawn;
  } catch (e) {
    throw new Error('This phone could not read that picture.');
  } finally { URL.revokeObjectURL(address); }
}

function carry(p) {
  return new Promise((resolve, reject) => {
    const x = p.xhr = new XMLHttpRequest();
    x.open('POST', 'api/upload');
    x.setRequestHeader('X-Hive', '1'); x.setRequestHeader('Content-Type', p.blob.type || 'application/octet-stream');
    x.setRequestHeader('X-Hive-Name', encodeURIComponent(p.name.slice(0, 80)));
    x.upload.addEventListener('progress', e => {
      if (!e.lengthComputable) return;
      p.percent = Math.min(99, Math.round(e.loaded / e.total * 100));
      if (p.label) p.label.textContent = p.percent + '%';
    });
    x.addEventListener('load', () => {
      let value = {};
      try { value = JSON.parse(x.responseText); } catch (e) { /* handled below */ }
      if (x.status === 401) show('pair');
      if (x.status === 200 && value.id) resolve(value); else reject(new Error(value.error || 'It did not reach your computer.'));
    });
    x.addEventListener('error', () => reject(new Error('Cannot reach Hive on your computer.')));
    x.addEventListener('abort', () => reject(new Error('Stopped.')));
    x.send(p.blob);
  });
}

async function upload(p, target) {
  const redraw = () => { if (room === target) renderTray(); };
  p.state = 'uploading'; p.percent = 0; p.error = ''; redraw();
  try {
    if (!p.blob) p.blob = await prepare(p.file);
    const kept = await carry(p);
    p.id = kept.id; p.name = kept.name; p.state = 'ready';
  } catch (e) { p.state = 'failed'; p.error = e.message; }
  if (!(drafts[target] || []).includes(p)) {          // removed while it was on its way
    if (p.id) ask('api/unattach', {id: p.id}).catch(() => {});
    return;
  }
  remember(target); redraw();
}

function addPictures(files) {
  if (!room) return;
  const target = room, mine = pictures(target);
  tell('');
  for (const file of files) {
    if (mine.length >= 8) { tell('Up to eight pictures fit in one message.'); break; }
    const p = {key: ++tileKey, name: file.name || 'picture', state: 'uploading', percent: 0, url: URL.createObjectURL(file), file: file};
    mine.push(p); pendingRequest = '';
    upload(p, target);
  }
}

function drop(p) {
  const mine = pictures(), at = mine.indexOf(p);
  if (at < 0) return;
  mine.splice(at, 1); pendingRequest = '';
  if (p.state === 'uploading' && p.xhr) p.xhr.abort();
  if (p.id) ask('api/unattach', {id: p.id}).catch(() => {});
  if (p.url.startsWith('blob:')) URL.revokeObjectURL(p.url);
  remember(room); renderTray();
}

$('attach').addEventListener('click', () => $('pick').click());
$('pick').addEventListener('change', () => { addPictures([...$('pick').files]); $('pick').value = ''; });
// Paste: a copied photo becomes an attached picture; copied text pastes as usual.
$('text').addEventListener('paste', event => {
  const data = event.clipboardData;
  if (!data) return;
  let files = [...(data.files || [])];
  if (!files.length) files = [...(data.items || [])].filter(i => i.kind === 'file').map(i => i.getAsFile()).filter(Boolean);
  files = files.filter(f => f.type.startsWith('image/'));
  if (!files.length) return;
  event.preventDefault(); addPictures(files);
});

// ── Speaking a message ──────────────────────────────────────────────────────────────────────────
// The microphone in the chat box records on the phone; the computer writes what was said into the draft. Nothing is
// sent by speaking. Cancelling, or leaving the chat, drops the recording, and an answer that comes late goes nowhere.
// The recording ends by itself: once the person has spoken, a pause of two seconds finishes it, as a second tap would.
// How long a pause counts as finished is this phone's own choice (This phone, on the Home page); 0 means never.
const NOTHING_MS = 10000;
const pause = () => { const kept = Number(localStorage.getItem('hive-voice-pause')); return [0, 1000, 2000, 3000, 5000].includes(kept) && localStorage.getItem('hive-voice-pause') !== null ? kept : 2000; };
$('pause').value = String(pause());
$('pause').addEventListener('change', () => localStorage.setItem('hive-voice-pause', $('pause').value));
let voice = null;
function voiceSay(text, cancel) { $('voiceText').textContent = text; $('voiceCancel').hidden = !cancel; $('voiceLine').hidden = !text; }
function voiceEnd() {
  if (voice) {
    clearInterval(voice.timer); clearInterval(voice.meter);
    if (voice.stream) voice.stream.getTracks().forEach(t => t.stop());
    if (voice.sound) voice.sound.close().catch(() => {});
  }
  voice = null; voiceSay('');
  $('mic').classList.remove('on', 'busy'); $('mic').setAttribute('aria-label', 'Speak your message'); $('send').disabled = sending;
}

async function startVoice() {
  tell('');
  const keyboard = ' The microphone key on your keyboard still works.';
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder)
    return tell((window.isSecureContext ? 'This browser cannot record here.' : 'The microphone only works at the https address of Hive.') + keyboard);
  const mine = voice = {room: room, parts: [], cancelled: false, phase: 'asking'};
  const Sound = window.AudioContext || window.webkitAudioContext;
  try { if (Sound) mine.sound = new Sound(); } catch (e) { /* no sound level: the second tap ends it */ }   // made in the tap itself, as phones require
  $('mic').classList.add('busy'); $('send').disabled = true;
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
  catch (e) {
    if (voice === mine) { voiceEnd(); tell("Hive may not use the microphone. Allow it for this page in your phone's settings, then try again."); }
    return;
  }
  if (voice !== mine) { stream.getTracks().forEach(t => t.stop()); return; }      // cancelled while the phone was asking
  mine.stream = stream;
  const kind = ['audio/mp4', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg'].find(k => MediaRecorder.isTypeSupported(k));
  try { mine.recorder = new MediaRecorder(stream, Object.assign({audioBitsPerSecond: 64000}, kind ? {mimeType: kind} : {})); }
  catch (e) { voiceEnd(); return tell('This browser cannot record here.' + keyboard); }
  mine.recorder.addEventListener('dataavailable', e => { if (e.data && e.data.size) mine.parts.push(e.data); });
  mine.recorder.addEventListener('stop', () => heard(mine, kind));
  mine.recorder.start(); mine.started = Date.now(); mine.phase = 'recording';
  $('mic').classList.remove('busy'); $('mic').classList.add('on'); $('mic').setAttribute('aria-label', 'Stop, and write what I said');
  const ends = hearTheEnd(mine) ? ' It stops by itself when you finish speaking.' : ' Tap the microphone again when you are done.';
  const tick = () => {
    const s = Math.floor((Date.now() - mine.started) / 1000);
    voiceSay('Listening… ' + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + ends, true);
    if (s >= 110) stopVoice(false);       // the computer takes up to two minutes
  };
  tick(); mine.timer = setInterval(tick, 500);
}

// Watches how loud the microphone is, ten times a second. Loud means well above the room's own noise, which it
// keeps learning. Speech, then quiet for two seconds: finished. No speech at all in ten seconds: dropped, with a
// word about it. If the phone gives no sound level to go by, nothing here acts and the second tap ends it as before.
function hearTheEnd(mine) {
  const sound = mine.sound, quiet = pause();
  if (!sound || !quiet) return false;
  try {
    if (sound.state === 'suspended') sound.resume();
    const meter = sound.createAnalyser(); meter.fftSize = 1024;
    sound.createMediaStreamSource(mine.stream).connect(meter);
    const wave = new Float32Array(meter.fftSize);
    let noise = 0.005, loud = 0, last = 0, alive = false;
    mine.meter = setInterval(() => {
      if (voice !== mine || mine.phase !== 'recording') return clearInterval(mine.meter);
      meter.getFloatTimeDomainData(wave);
      let sum = 0;
      for (const v of wave) sum += v * v;
      const level = Math.sqrt(sum / wave.length), now = Date.now();
      if (level > 0) alive = true;
      if (level > Math.max(0.015, noise * 3)) { loud += 100; last = now; }
      else noise = noise * 0.9 + level * 0.1;
      if (loud >= 300 && now - last > quiet) return stopVoice(false);
      if (loud < 300 && alive && now - mine.started > NOTHING_MS) { stopVoice(true); tell('I did not hear anything. Tap the microphone and try again.'); }
    }, 100);
    return true;
  } catch (e) { return false; }
}

function stopVoice(cancel) {
  if (!voice) return;
  if (cancel) voice.cancelled = true;
  if (voice.phase === 'recording') {
    const mine = voice;
    mine.phase = 'stopping'; clearInterval(mine.timer);
    try { mine.recorder.stop(); } catch (e) { heard(mine); }
  } else if (cancel) voiceEnd();
}

async function heard(mine, kind) {
  if (mine.stream) mine.stream.getTracks().forEach(t => t.stop());
  if (voice !== mine) return;
  if (mine.cancelled) return voiceEnd();
  const spoken = new Blob(mine.parts, {type: mine.recorder.mimeType || kind || 'audio/mp4'});
  if (!spoken.size) { voiceEnd(); return tell('Nothing was recorded. Try again.'); }
  mine.phase = 'writing'; $('mic').classList.remove('on'); $('mic').classList.add('busy');
  voiceSay('Writing what you said…', true);
  let text = '', failed = '';
  try { text = String((await ask('api/voice', spoken)).text || '').trim(); } catch (e) { failed = e.message; }
  if (voice !== mine) return;             // cancelled, or the person moved on: a late answer goes nowhere
  voiceEnd();
  if (failed || !text) return tell(failed || 'No speech was heard. Try again, closer to the phone.');
  if (room !== mine.room) return;
  const box = $('text');
  box.value = (box.value.trim() ? box.value.replace(/\s*$/, ' ') : '') + text;
  grow(); pendingRequest = ''; localStorage.setItem('hive-draft-' + room, box.value);
}

$('mic').addEventListener('click', () => { if (!voice) startVoice(); else if (voice.phase === 'recording') stopVoice(false); });
$('voiceCancel').addEventListener('click', () => stopVoice(true));
// A phone stops the microphone when the page is put away: keep what was said so far.
document.addEventListener('visibilitychange', () => { if (document.visibilityState !== 'visible' && voice && voice.phase === 'recording') stopVoice(false); });

// The composer. A draft survives leaving the page; a failed send keeps the text and pictures and reuses its request
// number, so pressing Send again can never post the same message twice.
function grow() { const t = $('text'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight + 2, window.innerHeight * 0.4) + 'px'; }
$('text').addEventListener('input', () => { grow(); pendingRequest = ''; if (room) localStorage.setItem('hive-draft-' + room, $('text').value); });
$('composer').addEventListener('submit', async event => {
  event.preventDefault();
  if (sending || !room || voice) return;
  const text = $('text').value.trim(), target = room, mine = pictures(target);
  if (mine.some(p => p.state === 'uploading')) return tell('Wait for the pictures to finish uploading, then press Send.');
  if (mine.some(p => p.state === 'failed')) return tell('A picture did not upload. Tap it to try again, or remove it, then press Send.');
  if (!text && !mine.length) return;
  sending = true; $('send').disabled = true; tell('');
  pendingRequest = pendingRequest || 'phone-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
  const files = mine.map(p => p.id);
  try {
    await ask('api/post', {room: target, text: text, request: pendingRequest, files: files});
    pendingRequest = ''; localStorage.removeItem('hive-draft-' + target);
    for (const p of mine) if (files.includes(p.id) && p.url.startsWith('blob:')) URL.revokeObjectURL(p.url);
    drafts[target] = mine.filter(p => !files.includes(p.id)); remember(target);
    if (room === target) { $('text').value = ''; grow(); renderTray(); await loadMessages(true); }
    loadState();
  } catch (e) {
    tell('Not sent: ' + e.message + ' Your text' + (files.length ? ' and pictures are' : ' is') + ' kept.');
  }
  sending = false; $('send').disabled = !!voice;
});

// ── Start ───────────────────────────────────────────────────────────────────────────────────────
async function start() {
  show('home'); stateMark = '';
  if (!await loadState() && !$('pair').hidden) return;
  clearInterval(stateTimer);
  stateTimer = setInterval(() => { if (document.visibilityState === 'visible') loadState(); }, ((state && state.refresh) || 8) * 1000);
}
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && $('pair').hidden) { loadState(); if (room) loadMessages(false); } });
history.replaceState({}, '');
start();
