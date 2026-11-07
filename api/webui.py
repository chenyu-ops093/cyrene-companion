"""接口版的聊天前端（纯 HTML + CSS + 原生 JS，不依赖任何前端框架）。

它和桌面版 Streamlit 共用同一套大脑，这里只是"另一张嘴"：
- 粉色渐变 + 毛玻璃气泡（与桌面版同款配色），她的真实头像
- 流式打字机：fetch + 逐块读取 NDJSON
- 贴纸：把 [happy] 这类暗号换成 /static/stickers 下的图片（含 surprise 别名）
- 语音：点一下调 /api/tts 播放
- 会话抽屉：列表 / 新建 / 切换 / 改名 / 删除 / 清空
- 记忆面板：统计 / 语义检索 / 记忆列表（可删单条）/ 记忆范围开关
- 轨迹：按会话回看 trace

为什么单独一个文件：以后写小程序/H5 时，这里的**取数逻辑**（登录、会话、流式解析、
贴纸别名、记忆接口）可以直接照搬，只换渲染层。
"""

PAGE = """<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#fff0f5">
<title>昔涟 API 试聊</title>
<link rel="icon" href="/static/stickers/love.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/static/icons/apple-touch-icon.png">
<meta name="theme-color" content="#fff0f5">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="昔涟">
<style>
  :root{--pink:#ffb6c1;--pink-deep:#ff9cac;--rose:#ff6b81;--ink:#5a4a4f;--line:rgba(255,182,193,.55)}
  *{box-sizing:border-box}
  html,body{height:100%}
  body{margin:0;font-family:system-ui,-apple-system,"Microsoft YaHei",sans-serif;color:var(--ink);
       background:linear-gradient(135deg,#fff0f5 0%,#fce4ec 50%,#f3e5f5 100%)}
  #app{max-width:780px;margin:0 auto;height:100%;display:flex;flex-direction:column;padding:10px 12px}
  header{display:flex;align-items:center;gap:10px;padding:2px 0 8px}
  header h3{color:var(--rose);margin:0;font-weight:600;letter-spacing:.5px;font-size:17px}
  #meta{color:var(--pink-deep);font-size:11.5px;font-style:italic;min-height:15px}
  .hgroup{flex:1;min-width:0}
  .iconbtn{border:0;background:rgba(255,255,255,.7);color:var(--pink-deep);border-radius:12px;
           width:38px;height:34px;font-size:17px;cursor:pointer;box-shadow:0 2px 8px rgba(255,156,172,.25)}
  main{flex:1;overflow:auto;padding:4px 2px}
  .msg{display:flex;gap:8px;margin:10px 0;align-items:flex-start}
  .msg.me{flex-direction:row-reverse}
  .avatar{width:34px;height:34px;border-radius:50%;flex:0 0 34px;background:#fff;
          border:2px solid #ffd0d8;object-fit:cover;box-shadow:0 2px 8px rgba(255,156,172,.25)}
  .bubble{background:rgba(255,255,255,.64);backdrop-filter:blur(12px);border:1px solid rgba(255,255,255,.75);
          border-radius:18px;padding:10px 14px;box-shadow:0 6px 16px rgba(255,156,172,.18);
          white-space:pre-wrap;line-height:1.75;font-size:15px;max-width:80%;word-break:break-word}
  .msg.me .bubble{background:linear-gradient(135deg,#ffe0e6,#ffc9d4);border-color:var(--line)}
  .sticker{width:26px;height:26px;vertical-align:middle;margin:0 3px;border-radius:6px}
  .toolbar{margin-top:6px;font-size:12.5px;color:#ff8fa3;display:flex;gap:12px}
  .toolbar span{cursor:pointer;user-select:none}
  .toolbar span:hover{color:var(--rose)}
  footer{display:flex;gap:8px;padding:8px 0 6px}
  input,select{font-family:inherit;font-size:15px;color:var(--ink)}
  #q{flex:1;padding:13px 20px;border:2px solid rgba(255,182,193,.9);border-radius:999px;outline:none;
     background:rgba(255,255,255,.8);box-shadow:0 4px 15px rgba(255,182,193,.32)}
  button.send{border:0;border-radius:999px;padding:13px 22px;font-size:15px;color:#fff;cursor:pointer;
     background:linear-gradient(135deg,#ffb6c1,#ff9cac);box-shadow:0 4px 12px rgba(255,156,172,.45)}
  button.send:active{transform:translateY(1px)}
  /* 抽屉 */
  #mask{position:fixed;inset:0;background:rgba(90,74,79,.28);opacity:0;pointer-events:none;transition:.2s}
  #mask.on{opacity:1;pointer-events:auto}
  #drawer{position:fixed;top:0;left:0;height:100%;width:min(90vw,360px);background:rgba(255,255,255,.92);
          backdrop-filter:blur(18px);box-shadow:6px 0 26px rgba(255,156,172,.3);transform:translateX(-102%);
          transition:transform .22s;display:flex;flex-direction:column;z-index:9}
  #drawer.on{transform:none}
  .drawer-head{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid var(--line)}
  .drawer-head b{color:var(--rose);flex:1}
  .drawer-body{flex:1;overflow:auto;padding:10px 14px 24px}
  .panel{margin:14px 0;padding:10px 12px;border:1px solid var(--line);border-radius:14px;background:rgba(255,255,255,.7)}
  .panel-title{font-size:13px;color:var(--pink-deep);margin-bottom:8px;display:flex;justify-content:space-between;align-items:center}
  .row{display:flex;gap:6px}
  .row input{flex:1;padding:8px 12px;border:1.5px solid var(--line);border-radius:10px;background:#fff}
  .mini{border:0;border-radius:10px;padding:8px 12px;font-size:13px;color:#fff;cursor:pointer;
        background:linear-gradient(135deg,#ffb6c1,#ff9cac);white-space:nowrap}
  .mini.ghost{background:rgba(255,255,255,.9);color:var(--pink-deep);border:1.5px solid var(--line)}
  .mini.danger{background:linear-gradient(135deg,#ffa7a7,#ff8080)}
  .list{max-height:230px;overflow:auto}
  .sitem{padding:8px 10px;border-radius:10px;cursor:pointer;font-size:13.5px;display:flex;gap:6px;align-items:center}
  .sitem:hover{background:rgba(255,240,245,.9)}
  .sitem.on{background:linear-gradient(135deg,#ffe3e9,#ffd0da)}
  .sitem .t{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .sitem .n{font-size:11px;color:#c9a3ab}
  .memo{padding:7px 9px;border-radius:10px;font-size:12.5px;line-height:1.55;background:rgba(255,255,255,.85);margin-bottom:6px;
        display:flex;gap:6px;align-items:flex-start}
  .memo .txt{flex:1;white-space:pre-wrap;word-break:break-word}
  .memo .del{color:#ff8080;cursor:pointer;font-size:12px}
  .small{font-size:12px;color:#a58b91;white-space:pre-wrap}
  .trace{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;line-height:1.6;white-space:pre-wrap;
         background:rgba(255,255,255,.9);border-radius:10px;padding:8px;max-height:260px;overflow:auto}
  .quick{display:flex;flex-wrap:wrap;gap:6px}
</style></head>
<body>

<div id="app">
  <header>
    <button class="iconbtn" id="btn-open" title="会话与记忆">☰</button>
    <div class="hgroup">
      <h3 id="title">昔涟</h3>
      <div id="meta">正在登录…</div>
    </div>
    <button class="iconbtn" id="btn-reload" title="重新加载当前会话">⟳</button>
  </header>
  <main id="log"></main>
  <footer>
    <input id="q" placeholder="说点什么…（Enter 发送）" autocomplete="off">
    <button class="send" id="btn-send">发送</button>
  </footer>
</div>

<div id="mask"></div>
<aside id="drawer">
  <div class="drawer-head">
    <button class="iconbtn" id="btn-close">✕</button>
    <b>会话与记忆</b>
    <button class="mini" id="btn-new">＋ 新会话</button>
  </div>
  <div class="drawer-body">
    <div class="panel">
      <div class="panel-title"><span>会话</span><span class="small" id="session-count"></span></div>
      <div class="list" id="session-list"></div>
    </div>

    <div class="panel">
      <div class="panel-title"><span>本会话</span></div>
      <div class="quick">
        <button class="mini ghost" id="btn-rename">重命名</button>
        <button class="mini ghost" id="btn-trace">执行轨迹</button>
        <button class="mini ghost" id="btn-clear">清空消息</button>
        <button class="mini danger" id="btn-delete">删除会话</button>
      </div>
      <div class="trace" id="trace-box" style="display:none;margin-top:8px"></div>
    </div>

    <div class="panel">
      <div class="panel-title"><span>长期记忆</span><span class="small" id="mem-stats"></span></div>
      <div class="row" style="margin-bottom:8px">
        <select id="scope" style="flex:1;padding:8px;border-radius:10px;border:1.5px solid var(--line);background:#fff">
          <option value="shared">跨会话共享（她一直记得你）</option>
          <option value="session">只在本会话里回忆</option>
        </select>
      </div>
      <div class="row" style="margin-bottom:8px">
        <input id="probe-input" placeholder="试试检索记忆…">
        <button class="mini" id="btn-probe">检索</button>
      </div>
      <div class="small" id="probe-result"></div>
      <div class="list" id="memory-list" style="margin-top:8px"></div>
      <div class="row" style="margin-top:6px">
        <button class="mini ghost" id="btn-more-memory">加载更多记忆</button>
      </div>
    </div>
  </div>
</aside>

<script>
const $ = (id) => document.getElementById(id);
const logEl = $('log'), metaEl = $('meta'), inputEl = $('q'), titleEl = $('title');

const state = {
  token: null, sessionId: null, sessions: [], scope: 'shared',
  knownStickers: new Set(), aliasMap: {}, memoryOffset: 0, busy: false,
  lastTurnId: null,
};

/* ---------------- 基础 ---------------- */
function escapeHtml(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
function renderStickers(text) {
  return escapeHtml(text).replace(/\\[([a-zA-Z_ ]+)\\]/g, (whole, name) => {
    const key = name.toLowerCase().trim().replace(/ /g, '_');
    const code = state.aliasMap[key] || key;
    if (!state.knownStickers.has(code)) return whole;
    return '<img class="sticker" src="/static/stickers/' + code + '.png" alt="' + code + '">';
  });
}
function toast(text) { metaEl.textContent = text; }

async function api(path, options = {}) {
  options.headers = Object.assign(
    {'Content-Type': 'application/json'},
    state.token ? {Authorization: 'Bearer ' + state.token} : {},
    options.headers || {}
  );
  const res = await fetch(path, options);
  if (!res.ok) throw new Error(res.status + ' ' + (await res.text()).slice(0, 140));
  return res.json();
}

function addMessage(role, html) {
  const row = document.createElement('div');
  row.className = 'msg' + (role === 'user' ? ' me' : '');
  const img = document.createElement('img');
  img.className = 'avatar';
  img.src = role === 'user' ? '/api/assets/avatar/user' : '/api/assets/avatar/xilian';
  const box = document.createElement('div');
  box.className = 'bubble';
  box.innerHTML = html;
  row.append(img, box);
  logEl.appendChild(row);
  logEl.scrollTop = logEl.scrollHeight;
  return box;
}

/* ---------------- 登录与初始化 ---------------- */
async function login() {
  let device = localStorage.getItem('xilian_device');
  if (!device) {
    device = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()));
    localStorage.setItem('xilian_device', device);
  }
  const me = await api('/api/login', {method: 'POST', body: JSON.stringify({device_id: device})});
  state.token = me.token;
  await loadStickers();
  await loadSessions(true);
  metaEl.textContent = '已连接 · ' + me.owner;
}

async function loadStickers() {
  try {
    const data = await api('/api/assets/stickers');
    (data.stickers || []).forEach((item) => {
      state.knownStickers.add(item.code);
      (item.aliases || []).forEach((alias) => { state.aliasMap[alias] = item.code; });
    });
  } catch (err) { console.warn('贴纸清单加载失败', err); }
}

/* ---------------- 会话 ---------------- */
async function loadSessions(pickFirst) {
  const data = await api('/api/sessions');
  state.sessions = data.sessions || [];
  if (pickFirst) {
    const wanted = data.created || (state.sessions[0] && state.sessions[0].id);
    if (wanted) await openSession(wanted);
  } else if (!state.sessions.some((s) => s.id === state.sessionId) && state.sessions[0]) {
    await openSession(state.sessions[0].id);
  }
  renderSessions();
}

function renderSessions() {
  const box = $('session-list');
  box.innerHTML = '';
  state.sessions.forEach((session) => {
    const item = document.createElement('div');
    item.className = 'sitem' + (session.id === state.sessionId ? ' on' : '');
    const text = document.createElement('div');
    text.className = 't';
    text.textContent = (session.title || '未命名');
    const count = document.createElement('div');
    count.className = 'n';
    count.textContent = (session.message_count || 0) + ' 条';
    item.append(text, count);
    item.onclick = () => openSession(session.id);
    box.appendChild(item);
  });
  $('session-count').textContent = state.sessions.length + ' 个';
}

async function openSession(sessionId) {
  state.sessionId = sessionId;
  state.memoryOffset = 0;
  $('trace-box').style.display = 'none';
  const session = state.sessions.find((s) => s.id === sessionId);
  titleEl.textContent = session ? (session.title || '昔涟') : '昔涟';
  logEl.innerHTML = '';
  try {
    const data = await api('/api/sessions/' + sessionId + '/messages?limit=100');
    (data.messages || []).forEach((message) => {
      const box = addMessage(message.role, renderStickers(message.content || ''));
      if (message.role === 'assistant') attachAssistantTools(box, message.content || '');
    });
    metaEl.textContent = '会话 ' + sessionId + ' · ' + (data.total || 0) + ' 条消息';
  } catch (err) {
    metaEl.textContent = '加载历史失败：' + err;
  }
  closeDrawer();
}

async function newSession() {
  const data = await api('/api/sessions', {method: 'POST', body: JSON.stringify({})});
  state.sessions.unshift(data.session);
  await openSession(data.session.id);
  renderSessions();
}

async function renameSession() {
  const session = state.sessions.find((s) => s.id === state.sessionId);
  const next = prompt('新的会话名', session ? session.title : '');
  if (!next) return;
  await api('/api/sessions/' + state.sessionId, {method: 'PATCH', body: JSON.stringify({title: next})});
  await loadSessions(false);
  const updated = state.sessions.find((s) => s.id === state.sessionId);
  titleEl.textContent = updated ? updated.title : next;
}

async function deleteSession() {
  if (!confirm('删除这个会话？消息与阶段性总结会一起删掉，长期记忆不受影响。')) return;
  await api('/api/sessions/' + state.sessionId, {method: 'DELETE'});
  state.sessionId = null;
  await loadSessions(true);
}

async function clearSession() {
  if (!confirm('清空这个会话的消息？长期记忆不受影响。')) return;
  const data = await api('/api/sessions/' + state.sessionId + '/clear', {method: 'POST', body: '{}'});
  logEl.innerHTML = '';
  metaEl.textContent = '已清空 ' + data.cleared + ' 条消息';
  await loadSessions(false);
}

async function showTrace() {
  const box = $('trace-box');
  if (box.style.display === 'block') { box.style.display = 'none'; return; }
  try {
    const data = await api('/api/sessions/' + state.sessionId + '/trace?limit=40');
    const lines = (data.events || []).map(describeEvent);
    box.textContent = lines.length ? lines.join('\\n') : '这个会话还没有轨迹记录';
    box.style.display = 'block';
  } catch (err) {
    box.textContent = '轨迹读取失败：' + err;
    box.style.display = 'block';
  }
}

function describeEvent(event) {
  const time = (event.timestamp || '').slice(-8);
  if (event.event) {
    if (event.event === 'output_pipeline') {
      const hits = (event.hits || []).join('、') || '无';
      return time + '  出口改写  ' + (event.original_chars ?? '?') + '字 → ' +
             (event.final_chars ?? '?') + '字  动过：' + hits;
    }
    const extra = [];
    if (event.tool) extra.push('工具=' + event.tool);
    if (event.memory_hits !== undefined) extra.push('记忆命中=' + event.memory_hits + ' 设定=' + event.lore_hits);
    if (event.mode) extra.push('模式=' + event.mode);
    if (event.status) extra.push('状态=' + event.status);
    if (event.saved !== undefined) extra.push('记忆写入=' + event.saved);
    if (event.elapsed_ms !== undefined) extra.push(event.elapsed_ms + 'ms');
    if (event.error) extra.push('错误=' + String(event.error).slice(0, 60));
    return time + '  ' + event.event + (extra.length ? '  (' + extra.join(' · ') + ')' : '');
  }
  if (event.step !== undefined) {
    const decision = event.decision || {};
    let what;
    if (decision.type === 'tool') what = '调用 ' + decision.tool + '(' + JSON.stringify(decision.args || {}) + ')';
    else if (decision.type === 'final') what = '给出最终回答';
    else what = JSON.stringify(decision).slice(0, 70);
    return time + '  第' + event.step + '步  ' + what;
  }
  return time + '  ' + JSON.stringify(event).slice(0, 90);
}

/* ---------------- 记忆 ---------------- */
async function loadMemoryStats() {
  try {
    const stats = await api('/api/memory/stats?session_id=' + state.sessionId);
    $('mem-stats').textContent = '对话 ' + stats.memory + ' 条 · 设定 ' + stats.lore +
      ' 段 · 本会话总结 ' + stats.summaries + ' 条';
  } catch (err) { $('mem-stats').textContent = '统计失败'; }
}

async function probeMemory() {
  const query = $('probe-input').value.trim();
  if (!query) return;
  $('probe-result').textContent = '检索中…';
  try {
    const data = await api('/api/memory/probe', {
      method: 'POST',
      body: JSON.stringify({query: query, session_id: state.sessionId, memory_scope: state.scope}),
    });
    const text = (data.text || '').trim();
    $('probe-result').textContent = '命中 ' + data.memory_hits + ' 条记忆 / ' + data.lore_hits + ' 段设定\\n' +
      (text ? text.slice(0, 400) : '（没有相关记忆）');
  } catch (err) { $('probe-result').textContent = '检索失败：' + err; }
}

async function loadMemories(more) {
  if (!more) { state.memoryOffset = 0; $('memory-list').innerHTML = ''; }
  try {
    const data = await api('/api/memories?limit=10&offset=' + state.memoryOffset);
    (data.memories || []).forEach(renderMemory);
    state.memoryOffset += (data.memories || []).length;
    if (!data.count) {
      $('memory-list').insertAdjacentHTML('beforeend', '<div class="small">没有更多记忆了</div>');
    }
  } catch (err) { $('memory-list').innerHTML = '<div class="small">加载失败：' + escapeHtml(err) + '</div>'; }
}

function renderMemory(memory) {
  const row = document.createElement('div');
  row.className = 'memo';
  const text = document.createElement('div');
  text.className = 'txt';
  text.textContent = (memory.ts ? memory.ts.slice(5, 16) + '  ' : '') + (memory.text || '');
  const del = document.createElement('div');
  del.className = 'del';
  del.textContent = '删除';
  del.onclick = async () => {
    if (!confirm('删除这条记忆？')) return;
    try {
      await api('/api/memories/' + encodeURIComponent(memory.id), {method: 'DELETE'});
      row.remove();
      loadMemoryStats();
    } catch (err) { alert('删除失败：' + err); }
  };
  row.append(text, del);
  $('memory-list').appendChild(row);
}

/* ---------------- 发消息 ---------------- */
function attachAssistantTools(box, text) {
  const bar = document.createElement('div');
  bar.className = 'toolbar';
  const speakBtn = document.createElement('span');
  speakBtn.textContent = '🔊 念给我听';
  speakBtn.onclick = () => speak(text, speakBtn);
  bar.appendChild(speakBtn);
  box.appendChild(bar);
}

async function speak(text, node) {
  node.textContent = '🔊 生成中…';
  try {
    const data = await api('/api/tts', {method: 'POST', body: JSON.stringify({text: text})});
    new Audio(data.url).play();
    node.textContent = '🔊 再听一次';
  } catch (err) {
    node.textContent = '🔇 语音失败';
    console.warn(err);
  }
}

async function send() {
  const text = inputEl.value.trim();
  if (!text || !state.token || state.busy) return;
  state.busy = true;
  inputEl.value = '';
  addMessage('user', renderStickers(text));
  const box = addMessage('assistant', '');
  let full = '';

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + state.token},
      body: JSON.stringify({text: text, session_id: state.sessionId, stream: true, memory_scope: state.scope}),
    });
    if (!res.ok) throw new Error(res.status + ' ' + (await res.text()).slice(0, 120));

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream: true});
      const lines = buffer.split('\\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === 'delta') {
          full += event.text;
          box.innerHTML = renderStickers(full);
          logEl.scrollTop = logEl.scrollHeight;
        } else if (event.type === 'start') {
          state.sessionId = event.session_id;
          state.lastTurnId = event.turn_id;
        } else if (event.type === 'done') {
          full = event.text || full;
          box.innerHTML = renderStickers(full);
          attachAssistantTools(box, full);
          metaEl.textContent = '会话 ' + state.sessionId + ' · ' + event.status +
            ' · 记忆' + (event.memory_saved ? '已写入' : '未写入') + ' · ' + event.elapsed_ms + 'ms';
        } else if (event.type === 'error') {
          box.textContent += '［错误］' + event.message;
        }
      }
    }
  } catch (err) {
    box.textContent += '［出错］' + err;
  } finally {
    state.busy = false;
    loadSessions(false);
    loadMemoryStats();
  }
}

/* ---------------- 抽屉 ---------------- */
function openDrawer() {
  $('drawer').classList.add('on');
  $('mask').classList.add('on');
  loadMemoryStats();
  loadMemories(false);
}
function closeDrawer() {
  $('drawer').classList.remove('on');
  $('mask').classList.remove('on');
}

$('btn-open').onclick = openDrawer;
$('btn-close').onclick = closeDrawer;
$('mask').onclick = closeDrawer;
$('btn-new').onclick = () => newSession().catch((err) => alert(err));
$('btn-rename').onclick = () => renameSession().catch((err) => alert(err));
$('btn-delete').onclick = () => deleteSession().catch((err) => alert(err));
$('btn-clear').onclick = () => clearSession().catch((err) => alert(err));
$('btn-trace').onclick = showTrace;
$('btn-probe').onclick = probeMemory;
$('btn-more-memory').onclick = () => loadMemories(true);
$('scope').onchange = (e) => { state.scope = e.target.value; };
$('btn-reload').onclick = () => openSession(state.sessionId);
$('btn-send').onclick = send;
inputEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });

login().catch((err) => { metaEl.textContent = '登录失败：' + err; });
</script>
</body></html>"""
