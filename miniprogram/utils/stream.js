/**
 * 流式对话（打字机效果）
 *
 * 两种通道都支持：
 *   1) 云调用 wx.cloud.callContainer（免白名单）
 *   2) 普通 wx.request + enableChunked
 *
 * 三种数据形态都能吃：
 *   a. 分块回调 onChunkReceived（最理想 → 真正的逐字）
 *   b. 没有分块回调，但 success 一次性拿到整段 NDJSON（云调用可能这样）→ 一次性解析，整段出现
 *   c. 直接拿到一个 JSON 对象
 *
 * 另外：小程序线上环境对 TextDecoder 支持不稳定，所以这里用的是自己写的
 * 跨分块 UTF-8 解码器，不依赖 TextDecoder。
 */
const { BASE_URL, USE_CLOUD_CALL, CLOUD_ENV, CLOUD_SERVICE } = require('./config');
const api = require('./api');

/** 可以跨分块拼接的 UTF-8 解码器 */
function createUtf8Decoder() {
  let pending = [];
  return function decode(arrayBuffer) {
    const incoming = Array.prototype.slice.call(new Uint8Array(arrayBuffer));
    const bytes = pending.concat(incoming);
    let out = '';
    let i = 0;

    while (i < bytes.length) {
      const b = bytes[i];
      let need = 0;
      let cp = 0;

      if (b < 0x80) {
        need = 1;
        cp = b;
      } else if ((b & 0xe0) === 0xc0) {
        need = 2;
        cp = b & 0x1f;
      } else if ((b & 0xf0) === 0xe0) {
        need = 3;
        cp = b & 0x0f;
      } else if ((b & 0xf8) === 0xf0) {
        need = 4;
        cp = b & 0x07;
      } else {
        i += 1;
        continue;
      }

      if (i + need > bytes.length) break;

      for (let k = 1; k < need; k += 1) {
        cp = (cp << 6) | (bytes[i + k] & 0x3f);
      }
      out += String.fromCodePoint(cp);
      i += need;
    }

    pending = bytes.slice(i);
    return out;
  };
}

/**
 * 发一轮对话
 * handlers: { onStart, onDelta, onDone, onError }
 */
function chatStream(options) {
  const handlers = options.handlers || {};
  const decode = createUtf8Decoder();

  let buffer = '';
  let finished = false;
  let sawChunk = false;
  let gotDelta = false;
  let settle = null;
  let attempt = 0;
  const MAX_RETRY = 1;

  function emitEvent(event) {
    if (!event || !event.type) return;
    if (event.type === 'start') {
      if (handlers.onStart) handlers.onStart(event);
    } else if (event.type === 'delta') {
      gotDelta = true;
      if (handlers.onDelta) handlers.onDelta(event.text || '');
    } else if (event.type === 'done') {
      finished = true;
      if (handlers.onDone) handlers.onDone(event);
      if (settle) settle(true);
    } else if (event.type === 'error') {
      finished = true;
      if (handlers.onError) handlers.onError(event.message || '服务端出错');
      if (settle) settle(false);
    }
  }

  /** 把一段文本按行喂进去（只处理完整的行） */
  function feed(text) {
    if (!text) return;
    buffer += text;
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (let i = 0; i < lines.length; i += 1) {
      const line = (lines[i] || '').trim();
      if (!line) continue;
      try {
        emitEvent(JSON.parse(line));
      } catch (err) {
        // 半行 JSON：留到下一块
      }
    }
  }

  /** success 回调里拿到整段响应时的处理 */
  function handleWholeBody(raw) {
    if (finished) return;
    if (raw && typeof raw === 'object') {
      emitEvent(raw);
    } else if (typeof raw === 'string' && raw.trim()) {
      const text = raw.trim();
      const looksLikeStream = text.indexOf('"type"') !== -1;
      if (looksLikeStream) {
        feed(raw);
      } else {
        // 不是我们的流（多半是网关/服务返回的错误页）：把原文当错误显示，别留空气泡
        finished = true;
        if (handlers.onError) handlers.onError('服务返回异常：' + text.slice(0, 200));
        if (settle) settle(false);
        return;
      }
    }
    if (!finished) {
      // 兜底：即使没解析出 done 事件，也不能让界面一直转圈
      finished = true;
      if (handlers.onDone) handlers.onDone({ type: 'done', text: '' });
      if (settle) settle(true);
    }
  }

  const payload = {
    text: options.text,
    session_id: options.sessionId || null,
    stream: true,
    memory_scope: options.memoryScope || 'shared',
    // 幂等编号：同一条消息重试时服务端会复用上次回复，不会多出一条"我的输入"
    client_id: options.clientId || null,
    // 图片（data URL）：带上它她就能"看见"
    image: options.image || null,
  };

  const header = {
    'content-type': 'application/json',
    Authorization: 'Bearer ' + api.getToken(),
  };

  return new Promise((resolve) => {
    settle = resolve;
    const useCloud = !!(USE_CLOUD_CALL && wx.cloud && wx.cloud.callContainer);
    let task = null;

    /** 失败处理：云调用偶发 102002 时，只要还没吐过字，就自动重试一次 */
    function handleFail(err) {
      const message = (err && err.errMsg) || '未知错误';
      const canRetry = useCloud && !sawChunk && !gotDelta && !finished && attempt < MAX_RETRY;
      if (canRetry) {
        attempt += 1;
        console.warn('[对话自动重试]', message);
        if (handlers.onRetry) handlers.onRetry();
        buffer = '';
        setTimeout(start, 600);
        return;
      }
      if (!finished) {
        finished = true;
        if (handlers.onError) handlers.onError('请求失败：' + message);
      }
      if (settle) settle(false);
    }

    const callbacks = {
      timeout: 180000,
      success(res) {
        if (sawChunk) {
          // 已经在分块里处理过了，只需要收尾
          if (!finished) {
            finished = true;
            if (handlers.onDone) handlers.onDone({ type: 'done', text: '' });
            if (settle) settle(true);
          }
          return;
        }
        handleWholeBody(res && res.data);
      },
      fail: handleFail,
    };

    function start() {
      try {
        if (useCloud) {
          const cloudHeader = Object.assign({ 'X-WX-SERVICE': CLOUD_SERVICE }, header);
          // 注意：这里【不传】enableChunked —— 云调用不一定认这个参数
          task = wx.cloud.callContainer(Object.assign({
            config: { env: CLOUD_ENV },
            path: '/api/chat',
            method: 'POST',
            header: cloudHeader,
            data: payload,
          }, callbacks));
        } else {
          task = wx.request(Object.assign({
            url: BASE_URL + '/api/chat',
            method: 'POST',
            header,
            data: payload,
            enableChunked: true,
          }, callbacks));
        }
      } catch (err) {
        handleFail({ errMsg: (err && err.message) || String(err) });
        return;
      }

      if (task && typeof task.onChunkReceived === 'function') {
        task.onChunkReceived((res) => {
          sawChunk = true;
          feed(decode(res.data));
        });
      }
    }

    start();
  });
}

/**
 * 两段式对话（云调用专用，推荐）
 *
 * 为什么用它：微信云调用网关约 16 秒就超时，而"草稿+润色"两轮模型调用
 * 碰上冷启动或长回答很容易超过。所以改成：
 *   ① POST /api/chat/job        → 立刻拿到任务号（毫秒级）
 *   ② GET  /api/chat/job/{id}   → 每秒问一次，每次请求都很短
 * 好处：长回答不再超时；而且每次轮询都能拿到"新增的文字"，打字机效果也回来了。
 *
 * options: { text, sessionId, clientId, handlers, interval, timeout }
 * handlers: { onStart, onDelta, onTick, onDone, onError }
 */
function chatJob(options) {
  const handlers = options.handlers || {};
  const interval = options.interval || 900;
  const maxWait = options.timeout || 180000;

  let jobId = null;
  let sessionId = options.sessionId || null;
  let sent = '';
  let finished = false;

  function emitDeltas(fullText) {
    if (typeof fullText !== 'string') return;
    if (fullText.length <= sent.length) return;
    const fresh = fullText.slice(sent.length);
    sent = fullText;
    if (handlers.onDelta) handlers.onDelta(fresh);
  }

  return new Promise((resolve) => {
    const deadline = Date.now() + maxWait;

    function fail(message) {
      if (finished) return;
      finished = true;
      if (handlers.onError) handlers.onError(message);
      resolve(false);
    }

    function done(payload) {
      if (finished) return;
      finished = true;
      emitDeltas(payload.text || sent);
      if (handlers.onDone) handlers.onDone(payload);
      resolve(true);
    }

    function poll() {
      if (finished) return;
      if (Date.now() > deadline) {
        fail('等太久了（超过 ' + Math.round(maxWait / 1000) + ' 秒），伙伴再发一次好不好？');
        return;
      }
      api
        .request('/api/chat/job/' + jobId)
        .then((job) => {
          if (job && job.session_id) sessionId = job.session_id;
          emitDeltas(job && job.text);
          if (handlers.onTick) handlers.onTick(job);
          if (job && job.status === 'done') {
            done({
              type: 'done',
              text: job.text || sent,
              status: 'completed',
              session_id: sessionId,
              turn_id: job.turn_id,
              elapsed_ms: job.elapsed_ms,
              memory_saved: job.memory_saved,
              duplicate: job.duplicate,
              trace: job.trace || [],
            });
            return;
          }
          if (job && job.status === 'error') {
            fail(job.error || '服务端出错');
            return;
          }
          setTimeout(poll, interval);
        })
        .catch((err) => {
          // 404 = 任务丢了（实例重启过）→ 让它按失败处理，界面会提示重发
          fail((err && err.message) || '查询任务失败');
        });
    }

    api
      .request('/api/chat/job', {
        method: 'POST',
        data: {
          text: options.text,
          session_id: options.sessionId || null,
          memory_scope: options.memoryScope || 'shared',
          client_id: options.clientId || null,
          image: options.image || null,
        },
      })
      .then((started) => {
        jobId = started && started.job_id;
        if (started && started.session_id) sessionId = started.session_id;
        if (!jobId) {
          fail('服务端没有返回任务号');
          return;
        }
        if (handlers.onStart) {
          handlers.onStart({ type: 'start', session_id: sessionId, job_id: jobId });
        }
        poll();
      })
      .catch((err) => {
        const code = err && err.code;
        if (code === 404 || code === 405) {
          // 后端还是旧版本（没有 /api/chat/job）→ 自动退回一次性流式请求，保证仍然能聊天
          console.warn('[两段式] 后端不支持该接口，退回流式请求：', err && err.message);
          if (handlers.onFallback) handlers.onFallback();
          chatStream({
            text: options.text,
            sessionId: options.sessionId,
            clientId: options.clientId,
            memoryScope: options.memoryScope,
            handlers,
          }).then(resolve);
          return;
        }
        fail((err && err.message) || '提交任务失败');
      });
  });
}

module.exports = { chatStream, chatJob, createUtf8Decoder };
