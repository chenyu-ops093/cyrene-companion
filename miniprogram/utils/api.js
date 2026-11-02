/**
 * 接口封装：登录、会话、历史、语音、贴纸
 *
 * 请求统一走这里：
 *   - 云调用模式（USE_CLOUD_CALL = true）→ wx.cloud.callContainer，免白名单
 *   - 普通模式 → wx.request + 公网域名
 * 两种模式的回调结构基本一致，所以上层页面代码不用关心用的哪种。
 */
const { BASE_URL, USE_CLOUD_CALL, CLOUD_ENV, CLOUD_SERVICE, USE_WECHAT_LOGIN } = require('./config');

const TOKEN_KEY = 'xilian_token';
const DEVICE_KEY = 'xilian_device';

function getToken() {
  return wx.getStorageSync(TOKEN_KEY) || '';
}

function setToken(token) {
  wx.setStorageSync(TOKEN_KEY, token || '');
}

function clearToken() {
  wx.removeStorageSync(TOKEN_KEY);
}

function deviceId() {
  let id = wx.getStorageSync(DEVICE_KEY);
  if (!id) {
    id = 'wxdev-' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
    wx.setStorageSync(DEVICE_KEY, id);
  }
  return id;
}

/** 云调用是否可用（wx.cloud 存在且初始化过） */
function cloudReady() {
  return !!(USE_CLOUD_CALL && wx.cloud && wx.cloud.callContainer);
}

/** 云调用报错时：完整打到 Console，并用弹窗显示一次（方便把错误发出来排查） */
let cloudErrorShown = false;
function reportCloudError(err, path) {
  const detail = (err && (err.errMsg || err.message)) || String(err);
  console.error('[云调用失败] path=' + path, err);
  if (cloudErrorShown) return;
  cloudErrorShown = true;
  wx.showModal({
    title: '云调用失败',
    content: detail + '\n\n（把这段发给我就能定位）',
    showCancel: false,
  });
}

/** 云调用一次 */
function cloudOnce(options) {
  return new Promise((resolve, reject) => {
    try {
      wx.cloud.callContainer(Object.assign({}, options, {
        success(res) {
          handleSuccess(res, resolve, reject);
        },
        fail(err) {
          // 标记为"传输层失败"，只有这种才值得重试
          reject({ __transport: true, errMsg: (err && err.errMsg) || '系统错误' });
        },
      }));
    } catch (err) {
      reject({ __transport: true, errMsg: (err && err.message) || String(err) });
    }
  });
}

/**
 * 云调用带自动重试
 *
 * 云调用偶发 102002（system error，通常是网关超时/抖动），实测重试一次就能成功。
 * 只对"传输层失败"重试；业务错误（401/404/500）不重试。
 */
function cloudWithRetry(options, remaining) {
  const left = remaining === undefined ? 1 : remaining;
  return cloudOnce(options).catch((err) => {
    const transport = err && err.__transport;

    // 业务错误（404 / 401 / 500…）：原样抛出，不要把真因盖成"未知错误"
    if (!transport) {
      throw err;
    }
    if (left <= 0) {
      reportCloudError(err, options.path);
      throw { code: -1, message: '云调用失败：' + ((err && err.errMsg) || '未知错误') };
    }
    console.warn('[云调用自动重试]', options.path, err.errMsg);
    return new Promise((resolve) => setTimeout(resolve, 600)).then(() => cloudWithRetry(options, left - 1));
  });
}

/** 响应体可能是字符串（云调用常见）也可能是对象 */
function parseBody(data) {
  if (typeof data === 'string') {
    try {
      return JSON.parse(data);
    } catch (err) {
      return null;
    }
  }
  return data;
}

function handleSuccess(res, resolve, reject) {
  const status = (res && res.statusCode) || 200;
  const body = parseBody(res && res.data);

  if (status >= 200 && status < 300) {
    resolve(body === null || body === undefined ? (res && res.data) : body);
    return;
  }
  if (status === 401) {
    clearToken();
    reject({ code: 401, message: '登录状态失效了，请退出重进' });
    return;
  }
  const detail = body && (body.detail || body.message);
  reject({ code: status, message: detail || ('请求失败（' + status + '）') });
}

function request(path, options) {
  const opts = options || {};
  const header = Object.assign({ 'content-type': 'application/json' }, opts.header || {});
  const token = getToken();
  if (token) header.Authorization = 'Bearer ' + token;
  const method = opts.method || 'GET';

  // 统一兜底：任何请求失败都上报一条（silent 的除外，避免上报自己触发上报）
  const guard = (promise) =>
    promise.catch((err) => {
      if (!opts.silent) {
        reportError(err && err.__transport ? 'transport' : 'request', path, (err && err.message) || err);
      }
      throw err;
    });

  if (cloudReady()) {
    return guard(
      cloudWithRetry({
        config: { env: CLOUD_ENV },
        path,
        method,
        header: Object.assign({ 'X-WX-SERVICE': CLOUD_SERVICE }, header),
        data: opts.data,
        timeout: 60000,
      })
    );
  }

  return guard(
    new Promise((resolve, reject) => {
      wx.request({
        url: BASE_URL + path,
        method,
        data: opts.data,
        header,
        timeout: 60000,
        success(res) {
          handleSuccess(res, resolve, reject);
        },
        fail(err) {
          reject({
            code: -1,
            message: '连不上服务器，检查：① 服务是否在运行 ② 地址填对了吗 ③ 同一个 WiFi 吗 ④ 域名有没有加白名单\n' +
              ((err && err.errMsg) || ''),
          });
        },
      });
    })
  );
}

// ---------------- 错误上报（帮我们定位"别人的 bug"） ----------------
// 只上报"哪个接口 + 什么错误 + 设备型号"，绝不上报聊天内容。
// 同一处错误 30 秒内只报一次；上报失败也不重试（避免把自己刷爆）。
const _reported = {};

function deviceLabel() {
  try {
    const info = wx.getSystemInfoSync();
    return ((info.model || '') + ' / ' + (info.system || '')).slice(0, 64);
  } catch (e) {
    return '';
  }
}

function reportError(kind, path, message, detail) {
  try {
    const key = kind + '|' + path + '|' + String(message || '').slice(0, 60);
    const now = Date.now();
    if (_reported[key] && now - _reported[key] < 30000) return;
    _reported[key] = now;
    // 清一下太久没用的键，别让内存无限长
    Object.keys(_reported).forEach((k) => {
      if (now - _reported[k] > 300000) delete _reported[k];
    });
    request('/api/report', {
      method: 'POST',
      silent: true,
      data: {
        kind: kind || 'error',
        path: String(path || '').slice(0, 200),
        message: String(message || '').slice(0, 500),
        detail: detail ? String(detail).slice(0, 2000) : null,
        device: deviceLabel(),
      },
    }).catch(() => {});
  } catch (e) {
    // 上报永远不打扰用户
  }
}

/**
 * 静态资源地址修正
 *
 * 后端返回的贴纸/语音地址是用「请求进来的那个域名」拼的；
 * 走云调用时那个域名可能是容器内部地址，手机加载不了。
 * 这里统一换成公网域名，保证 <image> 和音频能正常加载。
 */
function fixAssetUrl(url) {
  if (!url || typeof url !== 'string') return url;
  const match = url.match(/^https?:\/\/[^/]+(\/.*)$/i);
  if (!match) return url;
  return BASE_URL.replace(/\/$/, '') + match[1];
}

/** 微信登录（wx.login 拿 code）或开发模式（设备号） */
function login() {
  if (USE_WECHAT_LOGIN && wx.login) {
    return new Promise((resolve, reject) => {
      wx.login({
        success(res) {
          if (!res.code) {
            reject({ code: -1, message: 'wx.login 没拿到 code' });
            return;
          }
          request('/api/login', { method: 'POST', data: { code: res.code } })
            .then((data) => {
              setToken(data.token);
              resolve(data);
            })
            .catch(reject);
        },
        fail() {
          reject({ code: -1, message: '微信登录失败' });
        },
      });
    });
  }
  return request('/api/login', { method: 'POST', data: { device_id: deviceId() } }).then((data) => {
    setToken(data.token);
    return data;
  });
}

function health() {
  return request('/api/health');
}

function listSessions() {
  return request('/api/sessions');
}

function createSession(title) {
  return request('/api/sessions', { method: 'POST', data: { title: title || '' } });
}

function renameSession(sessionId, title) {
  return request('/api/sessions/' + sessionId, { method: 'PATCH', data: { title } });
}

function deleteSession(sessionId) {
  return request('/api/sessions/' + sessionId, { method: 'DELETE' });
}

function clearSession(sessionId) {
  return request('/api/sessions/' + sessionId + '/clear', { method: 'POST', data: {} });
}

function messages(sessionId, limit) {
  return request('/api/sessions/' + sessionId + '/messages?limit=' + (limit || 60));
}

function memoryStats(sessionId) {
  const suffix = sessionId ? ('?session_id=' + sessionId) : '';
  return request('/api/memory/stats' + suffix);
}

function tts(text) {
  return request('/api/tts', { method: 'POST', data: { text } }).then((data) => {
    if (data && data.url) data.url = fixAssetUrl(data.url);
    return data;
  });
}

/** 上传自己的头像（只能改自己的，改不了昔涟的） */
function uploadAvatar(dataUrl) {
  return request('/api/profile/avatar', { method: 'POST', data: { image: dataUrl } }).then((data) => {
    // 版本号 +1：让头像 URL 变化，绕过图片缓存
    const version = (wx.getStorageSync('xilian_avatar_v') || 1) + 1;
    wx.setStorageSync('xilian_avatar_v', version);
    return data;
  });
}

/** 恢复默认头像 */
function resetAvatar() {
  return request('/api/profile/avatar', { method: 'DELETE' }).then((data) => {
    const version = (wx.getStorageSync('xilian_avatar_v') || 1) + 1;
    wx.setStorageSync('xilian_avatar_v', version);
    return data;
  });
}

/** 抽今日涟漪签（给了会话就当成她的一条消息存进去） */
function drawFortune(sessionId) {
  return request('/api/fortune', {
    method: 'POST',
    data: { session_id: sessionId || null, save: true },
  });
}

/** 我写过的句子 */
function listBlessings() {
  return request('/api/fortune/blessings');
}

/** 写一句，加进自己的签池 */
function addBlessing(text) {
  return request('/api/fortune/blessings', { method: 'POST', data: { text } });
}

/** 删掉自己写过的一句 */
function removeBlessing(text) {
  return request('/api/fortune/blessings?text=' + encodeURIComponent(text), { method: 'DELETE' });
}

/** 她的留言：看一眼设置（不发） */
function proactiveStatus() {
  return request('/api/proactive');
}

/** 打开/关闭「她会主动给你留言」 */
function setProactive(enabled) {
  return request('/api/proactive', { method: 'PUT', data: { enabled: !!enabled } });
}

/** 打开小程序时问一次：该留就留（没有就立刻返回） */
function checkProactive() {
  return request('/api/proactive/check', { method: 'POST', data: {} });
}

/** 花圃：今天的花 + 最近 N 天 + 本周统计 + 六种花清单 */
function garden(days) {
  return request('/api/garden?days=' + (days || 30));
}

/** 种下今天的心情花 */
function plantMood(mood, note) {
  return request('/api/garden', { method: 'POST', data: { mood, note: note || null } });
}

/** 纪念日列表 */
function listMilestones() {
  return request('/api/milestones');
}

/** 记一个纪念日 */
function addMilestone(title, repeat) {
  return request('/api/milestones', { method: 'POST', data: { title, repeat: repeat || 'none' } });
}

/** 删掉一个纪念日 */
function deleteMilestone(id) {
  return request('/api/milestones/' + id, { method: 'DELETE' });
}

/** 专注：当前状态（重开小程序时恢复倒计时） */
function focusStatus() {
  return request('/api/focus');
}

/** 开始一段专注 */
function startFocus(minutes, task, sessionId) {
  return request('/api/focus', {
    method: 'POST',
    data: { minutes: minutes || 25, task: task || null, session_id: sessionId || null },
  });
}

/** 结束专注（她夸你） */
function finishFocus(sessionId) {
  const suffix = sessionId ? '?session_id=' + encodeURIComponent(sessionId) : '';
  return request('/api/focus/finish' + suffix, { method: 'POST', data: {} });
}

/** 放弃这一次专注 */
function cancelFocus() {
  return request('/api/focus', { method: 'DELETE' });
}

/** 头像地址：用户头像带令牌与版本号（自己的头像只有自己能看到） */
function avatarUrl(key) {
  if (key === 'user') {
    const version = wx.getStorageSync('xilian_avatar_v') || 1;
    return BASE_URL + '/api/assets/avatar/user?token=' + encodeURIComponent(getToken()) + '&v=' + version;
  }
  return BASE_URL + '/api/assets/avatar/' + key;
}

let stickerCodes = {};
let stickerAliases = {};

/** 贴纸清单（含 surprise → superise 这类别名） */
function loadStickers() {
  return request('/api/assets/stickers').then((data) => {
    stickerCodes = {};
    stickerAliases = {};
    (data.stickers || []).forEach((item) => {
      stickerCodes[item.code] = true;
      (item.aliases || []).forEach((alias) => {
        stickerAliases[alias] = item.code;
      });
    });
    return data;
  });
}

function stickerUrlFor(code) {
  return BASE_URL + '/static/stickers/' + code + '.png';
}

module.exports = {
  BASE_URL,
  cloudReady,
  fixAssetUrl,
  reportCloudError,
  cloudWithRetry,
  getToken,
  setToken,
  clearToken,
  login,
  health,
  request,
  listSessions,
  createSession,
  renameSession,
  deleteSession,
  clearSession,
  messages,
  memoryStats,
  tts,
  drawFortune,
  listBlessings,
  addBlessing,
  removeBlessing,
  proactiveStatus,
  setProactive,
  checkProactive,
  garden,
  plantMood,
  listMilestones,
  addMilestone,
  deleteMilestone,
  focusStatus,
  startFocus,
  finishFocus,
  cancelFocus,
  uploadAvatar,
  resetAvatar,
  loadStickers,
  stickerUrlFor,
  stickerTable: () => ({ codes: stickerCodes, aliases: stickerAliases }),
  avatarUrl,
  deviceId,
  reportError,
};
