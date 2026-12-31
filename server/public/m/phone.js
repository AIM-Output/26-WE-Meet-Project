'use strict';
// 휴대폰 화면 (요구사항정의서 C5) — PC 와 연결하고, 알림을 켜고, 온 알림과 PC 에서 고른 것을 본다. 종류마다 그리는 일은 views.js 가 한다.
// 로그인이 없다. 연결되면 서버가 이 브라우저에 쿠키를 주고(스크립트는 못 읽는다), 그것으로 알아본다.

const $ = (id) => document.getElementById(id);
const setText = (name, value) => {
  for (const el of document.querySelectorAll(`[data-text="${name}"]`)) el.textContent = value;
};
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

const ua = navigator.userAgent;
const isIOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const isInstalled = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const isKakao = /KAKAOTALK/i.test(ua);
// 카카오톡 · 인스타그램 같은 앱 안에서 열린 화면 — 알림을 받을 수 없고, 연결해도 사파리 · 크롬은 모른다
const isInsideApp =
  !isInstalled &&
  (isKakao ||
    /Instagram|FBAN|FBAV|NAVER\(|DaumApps|Line\/|everytime|; wv\)/i.test(ua) ||
    (isIOS && /AppleWebKit/.test(ua) && !/Safari\//.test(ua)));

const CODE_LENGTH = 8;
const TICK = 2000;
const ASK_AGAIN = 30_000;
const PUSH_WAIT = 15_000;
const STALE_DAYS = 3;

let state = null;
let subscription; // 이 브라우저가 알림을 받을 주소. undefined 는 아직 확인 전, null 은 없음
let installPrompt = null;

// ---------- 서버 ----------

async function api(method, path = '', body) {
  const response = await fetch(`/v1/m${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body && JSON.stringify(body),
  });
  const json = await response.json().catch(() => null);
  if (response.ok && json) return json;
  throw Object.assign(new Error(json?.error?.message ?? '잠시 뒤에 다시 해 주세요'), { status: response.status });
}

// ---------- 화면 바꾸기 ----------

let current = 'loading';

function show(view, message) {
  current = view;
  for (const el of document.querySelectorAll('[data-view]')) el.hidden = el.dataset.view !== view;
  const sky = $('sky');
  sky.toggleAttribute('hidden', view !== 'link' && view !== 'waiting');
  sky.dataset.sky = view === 'waiting' ? 'waiting' : 'idle';
  if (message) $('said').textContent = message;
}

// ---------- 연결 ----------

const cleanCode = (text) => text.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, CODE_LENGTH);
const spaced = (code) => code.replace(/^(.{4})(.+)$/, '$1 $2');

/** QR 로 들어왔으면 주소의 # 뒤에 코드가 있다 — 서버 기록에 남지 않게 # 뒤에 둔다. 읽고 나면 주소에서 지운다. */
function codeFromAddress() {
  const code = cleanCode(new URLSearchParams(location.hash.slice(1)).get('c') ?? '');
  if (code) history.replaceState(null, '', location.pathname);
  return code;
}

function showLink(code = '', { linked = false, error = '' } = {}) {
  $('link-title').textContent = linked ? '새로 연결할까요?' : code ? '이 휴대폰을 PC와 연결할까요?' : 'PC와 연결하기';
  $('link-lead').textContent = linked
    ? '이미 연결된 휴대폰입니다. 새로 연결하면 지금까지의 연결 대신 새 연결의 내용과 알림이 옵니다.'
    : code
      ? '연결하면 PC에서 고른 일정이나 과제 같은 것을 이 휴대폰에서 보고, 알림도 받습니다.'
      : isIOS && isInstalled
        ? '홈 화면에 추가한 유니버스는 처음 한 번 따로 연결해야 할 때가 있습니다. PC에서 [휴대폰 연결]을 다시 눌러 새 코드를 넣어 주세요.'
        : 'PC에서 유니버스를 열고 설정의 휴대폰에서 [휴대폰 연결]을 누르면 8자리 코드가 나옵니다.';
  $('keep-link').hidden = !linked;
  $('code').value = spaced(code);
  showCodeError(error);
  show('link', $('link-title').textContent);
}

function showCodeError(message) {
  $('code-error').textContent = message;
  $('code').setAttribute('aria-invalid', message ? 'true' : 'false');
}

/** PC 화면에 보일 이 휴대폰의 이름 */
async function phoneName() {
  if (isIOS) return /iPad/.test(ua) || navigator.platform === 'MacIntel' ? '아이패드' : '아이폰';
  let model = '';
  try {
    model = (await navigator.userAgentData?.getHighEntropyValues(['model']))?.model ?? '';
  } catch {
    // 이름을 못 읽어도 연결은 된다
  }
  model ||= /Android [\d.]+; ([^);]+)/.exec(ua)?.[1].replace(/ Build\/.*/, '').replace(/^SAMSUNG /, '') ?? '';
  if (!/Android/.test(ua)) return 'PC 브라우저';
  if (!model || model === 'K') return '안드로이드 휴대폰'; // 'K' 는 크롬이 기종을 숨길 때 쓰는 말
  return (model.startsWith('SM-') ? `갤럭시 ${model}` : model).slice(0, 40);
}

$('code').addEventListener('input', () => {
  const field = $('code');
  const atEnd = field.selectionStart === field.value.length;
  if (atEnd) field.value = spaced(cleanCode(field.value)); // 가운데를 고치는 중이면 커서가 튀지 않게 그대로 둔다
  showCodeError('');
});

$('link-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = event.submitter ?? event.target.querySelector('button');
  const code = cleanCode($('code').value);
  if (code.length < CODE_LENGTH) {
    showCodeError(`코드는 ${CODE_LENGTH}자리입니다`);
    $('code').focus();
    return;
  }
  button.disabled = true;
  try {
    state = await api('POST', '/claim', { code, name: await phoneName() });
    showWaiting();
  } catch (error) {
    showCodeError(error.status ? error.message : '인터넷에 닿지 못했습니다. 연결을 확인하고 다시 해 주세요');
  } finally {
    button.disabled = false;
  }
});

function showWaiting() {
  setText('name', state.name);
  setText('check', state.check);
  show('waiting', `PC에서 허용을 눌러 주세요. 확인 숫자는 ${state.check}입니다`);
  watchForAllow();
}

let watching = false;
async function watchForAllow() {
  if (watching) return;
  watching = true;
  while (current === 'waiting') {
    await wait(TICK);
    if (current !== 'waiting' || document.hidden) continue; // 다른 앱을 보는 동안은 묻지 않는다
    const next = await api('GET').catch(() => null); // 잠깐 끊긴 것은 다음 번에 다시 묻는다
    if (current !== 'waiting' || !next || next.state === 'waiting') continue;
    state = next;
    if (next.state === 'linked') {
      $('sky').dataset.sky = 'linked';
      await wait(still() ? 0 : 1000); // 별이 이어지는 것을 보여 주고 넘어간다
      tab = 'notices'; // 알림 켜기가 여기에 있다
      await showHome('연결되었습니다').catch(refresh); // 마침 통신이 끊겼거나 그새 PC 에서 끊었다. 처음부터 다시 묻는다
    } else {
      showLink('', { error: '연결되지 않았습니다. 시간이 지났거나 PC에서 거절했습니다. 새 코드로 다시 해 주세요' });
    }
  }
  watching = false;
}

// ---------- 알림 켜기 ----------

const wantsQuiet = () => localStorage.getItem('push') === 'off'; // [끄기]를 눌렀으면 저절로 다시 켜지 않는다
const worker = () => navigator.serviceWorker.register('/m/sw.js', { scope: '/m/' }).then(() => navigator.serviceWorker.ready);

function pushStep() {
  if (isIOS && !isInstalled) {
    const [, major, minor] = /OS (\d+)_(\d+)/.exec(ua) ?? [];
    return major && Number(major) + Number(minor) / 100 < 16.04 ? 'oldios' : 'addhome';
  }
  if (!('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window)) return isIOS ? 'oldios' : 'unsupported';
  if (!state.pushKey) return 'notready';
  if (Notification.permission === 'denied') return 'denied';
  if (subscription === undefined && Notification.permission === 'granted' && !wantsQuiet()) return state.push ? 'on' : 'checking';
  return state.push && subscription ? 'on' : 'off';
}

const toBytes = (base64url) => Uint8Array.from(atob(base64url.replaceAll('-', '+').replaceAll('_', '/')), (c) => c.charCodeAt(0));
const sameKey = (sub) => {
  const key = sub.options.applicationServerKey;
  return !key || String(new Uint8Array(key)) === String(toBytes(state.pushKey));
};

/** 구글 · 애플이 답하지 않으면 끝없이 기다리게 된다. 그쪽을 막아 둔 와이파이도 있다. */
const within = (ms, promise) => Promise.race([promise, wait(ms).then(() => Promise.reject(new Error('늦음')))]);

/** 받을 주소를 만들어 서버에 알린다. 허락은 이미 받은 뒤여야 한다. */
async function subscribe() {
  const { pushManager } = await worker();
  let sub = await pushManager.getSubscription();
  if (sub && !sameKey(sub)) {
    await sub.unsubscribe(); // 서버의 열쇠가 바뀌었다 — 예전 주소로는 더 오지 않는다
    sub = null;
  }
  sub ??= await within(PUSH_WAIT, pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(state.pushKey) }));
  if (!state.push || localStorage.getItem('endpoint') !== sub.endpoint) {
    const { endpoint, keys } = sub.toJSON();
    await api('PUT', '/push', { endpoint, p256dh: keys.p256dh, auth: keys.auth });
    localStorage.setItem('endpoint', endpoint);
  }
  subscription = sub;
  state.push = true;
}

/** 켜 둔 알림이 아직 살아 있는지 보고, 끊겼으면 조용히 다시 잇는다. */
async function keepPush() {
  if (['addhome', 'oldios', 'unsupported', 'notready'].includes(pushStep())) return;
  if (Notification.permission !== 'granted') {
    subscription = null;
    if (state.push) {
      await api('DELETE', '/push'); // 휴대폰 설정에서 껐다
      state.push = false;
    }
  } else if (!wantsQuiet()) {
    await subscribe();
  }
}

/** 열 때마다 확인한다. 받을 주소를 새로 만드는 데 오래 걸릴 수 있어서 목록을 보여 준 뒤에 따로 돈다. */
let checking = null;
function checkPush() {
  checking ??= keepPush()
    .catch(() => {})
    .finally(() => {
      subscription ??= null;
      checking = null;
      renderPush();
    });
}

async function turnOn(button) {
  button.disabled = true;
  button.textContent = '켜는 중';
  $('push-error').textContent = '';
  try {
    if ((await Notification.requestPermission()) === 'granted') {
      localStorage.removeItem('push');
      await subscribe();
      $('said').textContent = '알림을 켰습니다';
    }
  } catch (error) {
    $('push-error').textContent = error.status ? error.message : '알림을 켜지 못했습니다. 와이파이를 바꿔 보거나 잠시 뒤에 다시 해 주세요';
  } finally {
    button.disabled = false;
    button.textContent = '알림 켜기';
    renderPush();
  }
}

async function dropSubscription() {
  localStorage.removeItem('endpoint');
  const registration = await navigator.serviceWorker?.getRegistration('/m/');
  await (await registration?.pushManager?.getSubscription())?.unsubscribe();
  subscription = null;
}

async function turnOff() {
  await checking; // 확인하던 것이 끄고 난 뒤에 다시 켜지 않게
  localStorage.setItem('push', 'off');
  await api('DELETE', '/push');
  state.push = false;
  await dropSubscription();
  renderPush();
}

function renderPush() {
  const step = pushStep();
  for (const el of document.querySelectorAll('[data-push]')) el.hidden = el.dataset.push !== step;
  setText('push', { on: '켜짐', checking: '확인하는 중' }[step] ?? '꺼짐');
  $('push-off').hidden = step !== 'on';
  renderInstall();
  $('denied-help').textContent = isIOS
    ? '설정 앱의 알림에서 유니버스를 찾아 알림 허용을 켠 뒤 이 화면을 다시 열어 주세요.'
    : '주소 왼쪽의 그림을 누르고 권한에서 알림을 허용해 주세요. 홈 화면에 추가했다면 유니버스 그림을 길게 눌러 앱 정보의 알림에서 켤 수 있습니다.';
}

/**
 * 홈 화면에 추가하기. 브라우저가 할 수 있다고 알려 준 뒤에만 보인다(아이폰은 알려 주지 않는다. 위의 addhome 이 대신한다).
 * 알림을 켠 다음 까닭과 함께 한 번 권하고, [나중에] 뒤에는 아래쪽 버튼으로만 남긴다.
 */
function renderInstall() {
  const suggest = installPrompt && state && pushStep() === 'on' && localStorage.getItem('install') !== 'later';
  $('install-card').hidden = !suggest;
  $('install').hidden = !installPrompt || suggest;
}

// ---------- 보는 것 ----------

/** 알림의 종류 → 그림과 색 (앱 CategoryIcon.tsx 의 같은 알림과 같다) */
const KINDS = {
  academic: ['academic', 'green'],
  deadline: ['deadline', 'apricot'],
  change: ['change', 'sand'],
  briefing: ['briefing', 'yellow'],
  opportunity: ['opportunity', 'rose'],
  scholarship: ['scholarship', 'yellow'],
  attendance: ['attendance', 'blue'],
  exam: ['exam', 'apricot'],
  eclass: ['eclass', 'blue'],
  system: ['system', 'yellow'],
};
const NOTICES = { label: '알림', mark: ['bell', 'sand'] };

let home = null; // 서버가 준 것 { items: 알림, picks: { 종류: 자료 }, updatedAt }
let drawn = ''; // 그 가운데 지금 그려져 있는 것
let tab = localStorage.getItem('tab') ?? 'notices';

function noticeRow({ id, kind, title, body, at }) {
  const row = entry({ lead: [mark(KINDS[kind] ?? NOTICES.mark)], title, lines: [body, el('p', 'entry__line entry__line--when', clock(at))] });
  row.dataset.id = id;
  return row;
}

const byDay = (notices) => [...groupBy(notices, (n) => dayName(n.at))].flatMap(([day, group]) => [head(day), list(group.map(noticeRow))]);

function renderNotices() {
  const now = new Date();
  const notices = home.items.map((item) => ({ ...item, at: new Date(item.at) }));
  const past = notices.filter((n) => n.at <= now);
  // 내일 이후의 브리핑은 미리 만들어 둔 것이라 내용이 바뀐다 — 올 때까지 보여 주지 않는다
  const soon = notices.filter((n) => n.at > now && n.kind !== 'briefing').reverse();
  $('list').replaceChildren(...byDay(past));
  $('soon-list').replaceChildren(...byDay(soon));
  $('soon').hidden = soon.length === 0;
  setText('soon-count', soon.length);
  setText('soon-next', soon.length ? `가장 가까운 것 ${moment(soon[0].at)}` : '');
  $('empty').hidden = past.length > 0;
  setText(
    'empty',
    home.updatedAt && !Object.keys(home.picks).length
      ? 'PC에서 고른 것이 없습니다. PC의 휴대폰 설정에서 볼 것을 골라 주세요'
      : '아직 온 알림이 없습니다. 마감이 다가오거나 새 소식이 오면 여기에 모입니다',
  );
}

function renderPanel() {
  const { mark: picture, draw } = VIEWS[tab];
  const data = home.picks[tab];
  let nodes;
  try {
    nodes = data ? draw(data, home.picks) : [empty('아직 오지 않았습니다. PC의 유니버스가 켜져 있으면 곧 옵니다', picture)];
  } catch (error) {
    console.error(error); // PC 의 앱이 오래되어 모양이 다르다 — 다른 탭은 그대로 볼 수 있게
    nodes = [empty('이 내용을 보여 주지 못했습니다. PC의 유니버스를 새 버전으로 바꿔 주세요', picture)];
  }
  $('panel').replaceChildren(...nodes.filter(Boolean));
}

/** 고른 종류마다 탭 하나. 볼 것이 알림뿐이면 탭 줄이 없다 */
function renderTabs() {
  const nav = $('tabs');
  const kinds = ['notices', ...Object.keys(VIEWS).filter((kind) => kind in home.picks)];
  if (!kinds.includes(tab)) tab = 'notices';
  if (nav.dataset.kinds !== kinds.join()) {
    nav.dataset.kinds = kinds.join();
    nav.hidden = kinds.length < 2;
    nav.replaceChildren(
      ...kinds.map((kind) => {
        const { label, mark: picture } = VIEWS[kind] ?? NOTICES;
        const button = el('button', 'tab', mark(picture), label);
        button.type = 'button';
        Object.assign(button.dataset, { do: 'tab', tab: kind });
        return button;
      }),
    );
  }
  for (const button of nav.children) button.setAttribute('aria-current', button.dataset.tab === tab);
}

/** 언제의 내용인가 — 과제와 E클래스 글은 PC 가 E클래스를 확인한 때가 중요하다 */
function renderFresh() {
  const { checked } = home.picks[tab] ?? {};
  const at = checked ? localDate(checked) : home.updatedAt && new Date(home.updatedAt);
  $('fresh').textContent = !at
    ? 'PC가 보내는 중입니다. 오래 걸리면 PC의 유니버스가 켜져 있는지 봐 주세요'
    : `${moment(at)}에 ${checked ? 'E클래스를 확인한' : 'PC가 보낸'} 내용입니다.${daysLeft(at) > -STALE_DAYS ? '' : ' PC의 유니버스를 켜면 새로 옵니다.'}`;
}

function renderHome() {
  renderTabs();
  renderFresh();
  setText('tab', (VIEWS[tab] ?? NOTICES).label);
  $('notices').hidden = tab !== 'notices';
  $('panel').hidden = tab === 'notices';
  if (tab === 'notices') renderNotices();
  else renderPanel();
}

function openTab(button) {
  tab = button.dataset.tab;
  localStorage.setItem('tab', tab);
  renderHome();
  scrollTo({ top: 0, behavior: 'instant' });
  const nav = $('tabs');
  nav.scrollTo({ left: button.offsetLeft - (nav.clientWidth - button.offsetWidth) / 2, behavior: still() ? 'auto' : 'smooth' });
}

/** 알림을 눌러 들어왔으면(#n=…) 그 줄로 데려간다 */
function openNotice(hash) {
  const id = new URLSearchParams(hash.slice(1)).get('n');
  if (!id) return;
  history.replaceState(null, '', location.pathname);
  tab = 'notices';
  renderHome();
  const target = [...$('list').querySelectorAll('.entry')].find((row) => row.dataset.id === id);
  if (!target) return;
  target.scrollIntoView({ block: 'center' });
  requestAnimationFrame(() => target.classList.add('is-opened'));
}

/** 바뀐 것이 있을 때만 다시 그린다. 시각이 지나면 달라지는 것(지금 · D-3)이 있어서 한 시간에 한 번은 새로 그린다 */
async function loadHome() {
  const next = await api('GET', '/home');
  const key = new Date().getHours() + JSON.stringify(next);
  if (key === drawn) return;
  drawn = key;
  home = next;
  renderHome();
}

/** 보고 있는 동안 새 내용을 묻는다. 막 연결했으면 PC 가 보내는 데 몇 초 걸리므로 자주 묻는다 */
let asking = 0;
async function keepAsking() {
  const mine = ++asking;
  for (let n = 0; ; n += 1) {
    await wait(home.updatedAt || n > 30 ? ASK_AGAIN : TICK);
    if (mine !== asking || current !== 'home') return;
    if (document.hidden) continue; // 다시 볼 때 refresh 가 묻는다
    await loadHome().catch((error) => error.status === 401 && showLink()); // 401 은 PC 에서 끊은 것. 잠깐 끊긴 통신은 다음에 다시 묻는다
  }
}

async function showHome(message) {
  drawn = '';
  await loadHome();
  setText('name', state.name);
  renderPush();
  show('home', message);
  checkPush();
  keepAsking();
}

// ---------- 시작 ----------

async function refresh() {
  const { hash } = location;
  try {
    state = await api('GET');
    const code = codeFromAddress();
    if (code) return showLink(code, { linked: state.state === 'linked' });
    if (state.state === 'linked') {
      await showHome();
      return openNotice(hash);
    }
    return state.state === 'waiting' ? showWaiting() : showLink();
  } catch (error) {
    if (error.status === 401) return showLink(); // 여는 사이에 PC 에서 끊었다
    if (current !== 'home') show('offline', '인터넷에 닿지 못했습니다'); // 보던 목록이 있으면 그대로 둔다
  }
}

function showInsideApp() {
  setText('browser', isIOS ? '사파리로' : '크롬으로');
  if (isKakao) {
    $('open-outside').href = `kakaotalk://web/openExternal?url=${encodeURIComponent(location.href)}`;
    $('open-outside').hidden = false;
  }
  show('inapp', '다른 브라우저로 열어 주세요');
}

document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-do]');
  if (!button) return;
  const act = button.dataset.do;
  if (act === 'retry') {
    show('loading');
    await refresh();
  }
  if (act === 'other-code') showLink();
  if (act === 'tab') openTab(button);
  if (act === 'push-on') await turnOn(button);
  if (act === 'push-off') await turnOff().catch(() => ($('said').textContent = '끄지 못했습니다. 다시 해 주세요'));
  if (act === 'install') {
    const asking = installPrompt?.prompt();
    installPrompt = null; // 한 번만 쓸 수 있다. 그만뒀으면 브라우저가 나중에 다시 준다
    renderInstall();
    await asking;
  }
  if (act === 'install-later') {
    localStorage.setItem('install', 'later');
    renderInstall();
  }
  if (act === 'unlink') $('unlink-sheet').showModal();
});

$('unlink-sheet').addEventListener('close', async () => {
  if ($('unlink-sheet').returnValue !== 'yes') return;
  $('unlink-sheet').returnValue = '';
  try {
    state = await api('DELETE');
    localStorage.removeItem('push');
    await dropSubscription().catch(() => {});
    showLink();
  } catch {
    show('offline', '인터넷에 닿지 못했습니다');
  }
});

window.addEventListener('beforeinstallprompt', (event) => {
  event.preventDefault();
  installPrompt = event;
  renderInstall();
});
window.addEventListener('appinstalled', () => {
  installPrompt = null; // 브라우저의 메뉴로 추가했다
  renderInstall();
});

if (isInsideApp) {
  showInsideApp();
} else {
  refresh();
  // 다시 볼 때마다 새 목록을 가져온다. 기다리는 화면은 스스로 묻고 있고, 코드를 넣는 중이면 지우지 않는다
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && ['home', 'offline'].includes(current)) refresh();
  });
  window.addEventListener('hashchange', refresh);
  navigator.serviceWorker?.addEventListener('message', ({ data }) => {
    if (data.type === 'open' && data.hash) location.hash = data.hash;
    else if (current === 'home') refresh();
  });
}
