/**
 * 聊天页：和小程序里"和她说话"的主界面
 */
const api = require('../../utils/api');
const stream = require('../../utils/stream');
const textUtil = require('../../utils/text');
const imageUtil = require('../../utils/image');
const { MAX_INPUT_CHARS, CHAT_BACKGROUND, CHAT_BG_DIM, USE_JOB_MODE } = require('../../utils/config');

Page({
  data: {
    messages: [],
    input: '',
    sending: false,
    status: '正在连接…',
    sessionTitle: '昔涟',
    xilianAvatar: api.avatarUrl('xilian'),
    userAvatar: api.avatarUrl('user'),
    scrollInto: '',
    showTts: true,
    tipText: '她记得这段对话里聊过的内容',
    keyboardHeight: 0,
    // 待发送的图片：pendingImage 是 base64（发给后端），pendingPreview 是本地预览路径
    pendingImage: '',
    pendingPreview: '',
    // 今天是否已抽过签（同一天重复抽只会得到同一支，避免刷屏）
    fortuneDay: '',
    // 专注（轻量番茄钟）
    focus: { active: false, left: '', task: '' },
    // 聊天背景图：配置为空或图片加载失败时，自动回退成粉色渐变
    chatBg: CHAT_BACKGROUND || '',
    chatBgShow: !!CHAT_BACKGROUND,
    chatBgDim: typeof CHAT_BG_DIM === 'number' ? CHAT_BG_DIM : 0.5,
  },

  /** 背景图加载失败：静默忽略，不留破图 */
  onBgError() {
    console.warn('[背景图] 加载失败，回退成粉色渐变:', this.data.chatBg);
    this.setData({ chatBgShow: false });
  },

  /** 键盘弹出/收起：把整页底部留出键盘高度，这样聊天记录不会被挡住 */
  onKeyboardHeight(e) {
    const height = (e && e.detail && e.detail.height) || 0;
    this.setData({ keyboardHeight: height });
    if (height > 0) this.scrollToBottom();
  },

  // ---------------- 识图：选图 / 预览 / 取消 ----------------
  onPickImage() {
    const self = this;
    imageUtil.pickImage((dataUrl, previewPath) => {
      self.setData({ pendingImage: dataUrl, pendingPreview: previewPath });
      self.scrollToBottom();
    });
  },

  onClearImage() {
    this.setData({ pendingImage: '', pendingPreview: '' });
  },

  onPreviewImage(e) {
    const src = e.currentTarget.dataset.src;
    if (!src) return;
    wx.previewImage({ urls: [src], current: src });
  },

  // ---------------- 涟漪签（每日占卜） ----------------
  onDrawFortune() {
    const self = this;
    if (this.data.sending) {
      wx.showToast({ title: '她还在说呢，等一下下~', icon: 'none' });
      return;
    }
    const today = new Date();
    const dayKey = today.getFullYear() + '-' + (today.getMonth() + 1) + '-' + today.getDate();
    if (this.data.fortuneDay === dayKey) {
      wx.showToast({ title: '今天的签已经抽过啦，明天再来～', icon: 'none' });
      return;
    }

    wx.showLoading({ title: '摇签中…' });
    api
      .drawFortune(this.data.sessionId)
      .then((data) => {
        wx.hideLoading();
        if (!data || !data.ok) {
          wx.showToast({ title: '抽签失败，等下再试', icon: 'none' });
          return;
        }
        const messages = this.data.messages.slice();
        messages.push(this.toMessage('assistant', data.text || '', messages.length));
        this.setData({ messages, fortuneDay: dayKey, status: '今日签：' + (data.day || '') });
        this.scrollToBottom();
      })
      .catch((err) => {
        wx.hideLoading();
        wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
      });
  },

  // ---------------- 我的头像（只能改自己的） ----------------
  onAvatarTap(e) {
    const role = (e.currentTarget.dataset || {}).role;
    if (role !== 'user') {
      wx.showToast({ title: '她的头像是她的，改不了哦~', icon: 'none' });
      return;
    }
    const self = this;
    wx.showActionSheet({
      itemList: ['换我的头像', '恢复默认头像'],
      success(res) {
        if (res.tapIndex === 0) {
          imageUtil.changeMyAvatar((url) => self.setData({ userAvatar: url }));
        } else if (res.tapIndex === 1) {
          imageUtil.resetMyAvatar((url) => self.setData({ userAvatar: url }));
        }
      },
      fail() {},
    });
  },

  onLoad() {
    this.audio = null;
    this.boot();
  },

  onShow() {
    // 从「会话」页切换会话回来时，重新读一遍设置
    const app = getApp();
    if (app.globalData.sessionId && app.globalData.sessionId !== this.data.sessionId) {
      this.setData({ sessionId: app.globalData.sessionId });
      this.loadHistory();
    }
    // 切回来时检查专注状态（可能在你切走的时候到点了）
    if (this.booted) this.restoreFocus();
  },

  onUnload() {
    if (this.audio) this.audio.destroy();
    this.stopFocusTimer();
  },

  // ---------------- 专注（轻量番茄钟） ----------------
  /** 点 ⏱：选时长，马上开始（不花模型调用） */
  onStartFocus() {
    if (this.data.focus.active) {
      wx.showToast({ title: '正在专注中，先结束这一次吧', icon: 'none' });
      return;
    }
    const self = this;
    wx.showActionSheet({
      itemList: ['15 分钟', '25 分钟（推荐）', '45 分钟'],
      success(res) {
        const minutes = [15, 25, 45][res.tapIndex] || 25;
        wx.showLoading({ title: '开始…' });
        api
          .startFocus(minutes, '', self.data.sessionId)
          .then((data) => {
            wx.hideLoading();
            if (!data || !data.ok) {
              wx.showToast({ title: '没能开始', icon: 'none' });
              return;
            }
            if (data.line) {
              const messages = self.data.messages.slice();
              messages.push(self.toMessage('assistant', data.line, messages.length));
              self.setData({ messages });
              self.scrollToBottom();
            }
            self.beginFocus({ minutes: data.minutes, task: data.task, endsAt: data.ends_at, remainingSec: data.remaining_sec });
          })
          .catch((err) => {
            wx.hideLoading();
            wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
          });
      },
      fail() {},
    });
  },

  /** 把服务端的时间字符串转成毫秒时间戳（兼容 iOS 的 JS 引擎） */
  parseServerTime(text) {
    // 服务端给的是 "2026-10-17T13:16:24" 这种格式；
    // iOS 的 new Date('2026-10-17T13:16:24') 会得到 Invalid Date，所以按数字拆开构造
    const match = String(text || '').match(/(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/);
    if (!match) return 0;
    return new Date(
      Number(match[1]),
      Number(match[2]) - 1,
      Number(match[3]),
      Number(match[4]),
      Number(match[5]),
      Number(match[6])
    ).getTime();
  },

  /** 开始倒计时（时间戳存本地，切后台/重开都能恢复） */
  beginFocus(payload) {
    const data = payload || {};
    // 首选"还剩多少秒"（服务端算好的，不受时区影响）；没有才去解析时间字符串
    let endsAtMs = 0;
    if (typeof data.remainingSec === 'number' && data.remainingSec > 0) {
      endsAtMs = Date.now() + data.remainingSec * 1000;
    } else if (data.remainingSec === 0) {
      endsAtMs = Date.now();
    } else {
      endsAtMs = this.parseServerTime(data.endsAt);
    }
    if (!endsAtMs) {
      console.warn('[专注] 结束时间解析失败', data);
      wx.showToast({ title: '专注时间没读到，重新开始一次吧', icon: 'none' });
      return;
    }

    wx.setStorageSync('xilian_focus', {
      endsAtMs,
      endsAt: data.endsAt || '',
      task: data.task || '',
      minutes: data.minutes || 25,
    });
    this.focusEndsAt = endsAtMs;
    this.setData({
      focus: {
        active: true,
        task: data.task || '',
        left: this.formatLeft(endsAtMs - Date.now()),
      },
    });
    this.startFocusTimer();
  },

  formatLeft(ms) {
    if (!ms || isNaN(ms)) return '--:--';
    const total = Math.max(0, Math.floor(ms / 1000));
    const mm = String(Math.floor(total / 60)).padStart(2, '0');
    const ss = String(total % 60).padStart(2, '0');
    return mm + ':' + ss;
  },

  startFocusTimer() {
    this.stopFocusTimer();
    const self = this;
    this.focusTimer = setInterval(() => {
      const left = self.focusEndsAt - Date.now();
      if (left <= 0) {
        self.stopFocusTimer();
        self.finishFocusNow();
        return;
      }
      self.setData({ 'focus.left': self.formatLeft(left) });
    }, 1000);
  },

  stopFocusTimer() {
    if (this.focusTimer) {
      clearInterval(this.focusTimer);
      this.focusTimer = null;
    }
  },

  /** 到点（或你回来发现已经过了）：结账 + 她夸你 */
  finishFocusNow() {
    const self = this;
    this.setData({ focus: { active: false, left: '', task: '' } });
    wx.removeStorageSync('xilian_focus');
    api
      .finishFocus(this.data.sessionId)
      .then((data) => {
        if (data && data.ok && data.line) {
          const messages = self.data.messages.slice();
          messages.push(self.toMessage('assistant', data.line, messages.length));
          self.setData({ messages, status: '完成专注 ♪' });
          self.scrollToBottom();
        }
      })
      .catch(() => {});
  },

  /** 中途放弃 */
  onCancelFocus() {
    const self = this;
    wx.showModal({
      title: '放弃这一次专注？',
      content: '这次不会记进今天的专注记录。',
      success(res) {
        if (!res.confirm) return;
        self.stopFocusTimer();
        self.setData({ focus: { active: false, left: '', task: '' } });
        wx.removeStorageSync('xilian_focus');
        api.cancelFocus().catch(() => {});
      },
    });
  },

  /** 重开小程序 / 切回来：恢复倒计时；已经过期就直接结账 */
  restoreFocus() {
    const self = this;
    const cached = wx.getStorageSync('xilian_focus');
    api
      .focusStatus()
      .then((data) => {
        if (!data) return null;
        if (data.active) {
          self.beginFocus({
            minutes: data.minutes,
            task: data.task,
            endsAt: data.ends_at,
            remainingSec: data.remaining_sec,
          });
          return null;
        }
        if (data.overdue) {
          // 时间早就到了（小程序被切走/关掉），回来时直接结账
          wx.removeStorageSync('xilian_focus');
          return self.finishFocusNow();
        }
        if (cached && (cached.endsAtMs || cached.endsAt)) {
          // 服务端说没有、本地却有：可能刚被别人清了，忽略本地缓存
          wx.removeStorageSync('xilian_focus');
        }
        return null;
      })
      .catch(() => {
        // 网络不通时，先用本地缓存把倒计时显示出来，别让用户干等
        const left = (cached && cached.endsAtMs) || 0;
        if (left && left > Date.now()) {
          self.beginFocus({
            minutes: cached.minutes,
            task: cached.task,
            endsAt: cached.endsAt,
            remainingSec: Math.round((left - Date.now()) / 1000),
          });
        }
      });
  },

  /** 登录 → 拉贴纸 → 拉会话 → 拉历史 */
  boot() {
    api
      .login()
      .then(() => api.loadStickers())
      .then(() => api.listSessions())
      .then((data) => {
        const sessions = data.sessions || [];
        const sessionId = data.created || (sessions.length ? sessions[0].id : '');
        getApp().globalData.sessionId = sessionId;
        const current = sessions.filter((s) => s.id === sessionId)[0];
        this.setData({
          sessionId,
          sessionTitle: (current && current.title) || '昔涟',
          status: '已连接',
        });
        this.refreshTip(sessionId);
        if (sessionId) return this.loadHistory();
        return null;
      })
      .then(() => this.checkProactive())
      .then(() => {
        this.booted = true;
        return this.restoreFocus();
      })
      .catch((err) => {
        this.setData({ status: '连接失败：' + (err.message || err) });
      });
  },

  /** 问她有没有给你留话（一天最多一条；没有就立刻返回，不花钱） */
  checkProactive() {
    return api
      .checkProactive()
      .then((data) => {
        if (!data || !data.sent) return null;
        this.setData({ status: '她给你留了一句话 ♪' });
        // 留话落在"最近那个会话"里，如果当前不是它，就跟过去
        if (data.session_id && data.session_id !== this.data.sessionId) {
          getApp().globalData.sessionId = data.session_id;
          this.setData({ sessionId: data.session_id });
        }
        return this.loadHistory();
      })
      .catch(() => null);   // 留言失败绝不打扰正常聊天
  },

  /** 按后端真实状态显示记忆提示（云端关掉长期记忆时文案会不一样） */
  refreshTip(sessionId) {
    api
      .memoryStats(sessionId)
      .then((stats) => {
        // 后端版本较老时可能没有这个字段，那就用中性文案，别乱下结论
        let tip = '她记得这段对话里聊过的内容';
        if (stats.long_term_memory === true) tip = '她记得这段对话，也能跨会话记住你';
        else if (stats.long_term_memory === false) tip = '她只记得当前这段对话里聊过的内容';
        this.setData({ tipText: tip });
      })
      .catch(() => {});
  },

  loadHistory() {
    const sessionId = this.data.sessionId;
    if (!sessionId) return Promise.resolve();
    return api
      .messages(sessionId, 60)
      .then((data) => {
        const messages = (data.messages || []).map((item, index) =>
          this.toMessage(item.role, item.content, index, item.image_url ? api.fixAssetUrl(item.image_url) : '')
        );
        this.setData({ messages, status: '共 ' + (data.total || messages.length) + ' 条消息' });
        this.scrollToBottom();
        return data;
      })
      .catch((err) => {
        this.setData({ status: '加载历史失败：' + (err.message || err) });
      });
  },

  toMessage(role, content, index, imageUrl) {
    return {
      key: 'm' + index + '-' + role + '-' + String(content || '').length + '-' + String(imageUrl || '').length,
      role,
      text: content || '',
      segments: textUtil.parse(content || ''),
      imageUrl: imageUrl || '',
      showTts: role === 'assistant' && !!content,
      speaking: false,
    };
  },

  onInput(e) {
    const value = e.detail.value || '';
    this.setData({ input: value.length > MAX_INPUT_CHARS ? value.slice(0, MAX_INPUT_CHARS) : value });
  },

  /** 发一轮对话（支持"只发图片"或"图文一起"） */
  onSend() {
    const text = (this.data.input || '').trim();
    const image = this.data.pendingImage || '';
    const preview = this.data.pendingPreview || '';

    if (!text && !image) return;
    if (this.data.sending) {
      wx.showToast({ title: '她还在说呢，等一下下~', icon: 'none' });
      return;
    }

    const messages = this.data.messages.slice();
    messages.push(this.toMessage('user', text, messages.length, preview));
    const replyIndex = messages.length;
    messages.push({
      key: 'm' + replyIndex + '-pending',
      role: 'assistant',
      text: '',
      segments: [{ type: 'text', v: '…', idx: 0 }],
      showTts: false,
    });
    this.setData({ messages, input: '', sending: true, status: '她正在想…', pendingImage: '', pendingPreview: '' });
    this.scrollToBottom();

    let full = '';
    let lastFlush = 0;
    const self = this;
    // 这条消息的幂等编号：万一云调用超时自动重试，服务端靠它识别"是同一条"
    const clientId = 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);

    // 两种对话方式：
    //   两段式（推荐，云调用下不被 16 秒超时限制） / 一次性流式请求
    const run = USE_JOB_MODE ? stream.chatJob : stream.chatStream;

    run({
      text,
      sessionId: this.data.sessionId,
      clientId,
      image: image || null,
      handlers: {
        onStart(event) {
          getApp().globalData.sessionId = event.session_id;
          self.setData({ sessionId: event.session_id, status: '思考中…' });
        },
        onRetry() {
          // 一次性模式下的自动重试：告诉伙伴一声，别以为卡住了
          self.setData({ status: '网络抖了一下，人家再试一次…' });
        },
        onFallback() {
          // 后端还是旧版本（没有两段式接口）→ 自动换成一次性请求
          self.setData({ status: '换一种方式再试…' });
        },
        onTick(job) {
          // 两段式：还在跑，用状态栏显示等待时长，让人有"她在想"的感觉
          const waited = Math.round((job.elapsed_ms || 0) / 1000);
          self.setData({ status: '人家在认真想… ' + waited + 's' });
        },
        onDelta(chunk) {
          full += chunk;
          const now = Date.now();
          if (now - lastFlush > 120) {
            // 节流：别每个字都 setData，否则会卡
            lastFlush = now;
            self.updateReply(replyIndex, full, false);
          }
        },
        onDone(event) {
          const finalText = event.text || full;
          self.updateReply(replyIndex, finalText, true);
          self.setData({
            sending: false,
            status: (event.status === 'completed' ? '完成' : event.status) + ' · ' + (event.elapsed_ms || 0) + 'ms',
          });
          self.scrollToBottom();
          // 她这一轮如果启动了专注，把倒计时条挂上
          if (event.focus && event.focus.active) {
            self.beginFocus({
              minutes: event.focus.minutes,
              task: event.focus.task,
              endsAt: event.focus.ends_at,
              remainingSec: event.focus.remaining_sec,
            });
          }
        },
        onError(message) {
          self.updateReply(replyIndex, (full || '') + '\n［出错］' + message, true);
          self.setData({ sending: false, status: '出错了' });
        },
      },
    }).then(() => {
      if (self.data.sending) self.setData({ sending: false });
    });
  },

  updateReply(index, content, done) {
    const messages = this.data.messages.slice();
    if (!messages[index]) return;
    messages[index] = Object.assign({}, messages[index], {
      key: 'm' + index + '-' + content.length + '-' + (done ? 'done' : 'live'),
      text: content,
      segments: textUtil.parse(content),
      showTts: done && !!content,
    });
    this.setData({ messages });
    if (done) this.scrollToBottom();
  },

  scrollToBottom() {
    const messages = this.data.messages;
    if (!messages.length) return;
    this.setData({ scrollInto: 'm' + (messages.length - 1) });
  },

  /** 让她念出来 */
  onSpeak(e) {
    const index = e.currentTarget.dataset.index;
    const message = this.data.messages[index];
    if (!message || !message.text) return;

    wx.showLoading({ title: '生成语音…' });
    api
      .tts(message.text)
      .then((data) => {
        wx.hideLoading();
        if (this.audio) this.audio.destroy();
        this.audio = wx.createInnerAudioContext();
        this.audio.src = data.url;
        this.audio.play();
      })
      .catch((err) => {
        wx.hideLoading();
        wx.showToast({ title: '语音失败：' + (err.message || ''), icon: 'none' });
      });
  },

  /** 复制某条消息（长按） */
  onLongPress(e) {
    const index = e.currentTarget.dataset.index;
    const message = this.data.messages[index];
    if (!message) return;
    wx.setClipboardData({ data: message.text || '' });
  },

  goSessions() {
    wx.navigateTo({ url: '/pages/sessions/sessions' });
  },

  openMemoryInfo() {
    api
      .memoryStats(this.data.sessionId)
      .then((stats) => {
        const lines = [
          '会话数：' + stats.sessions,
          '消息总结：' + stats.summaries + ' 条（本会话）',
          '长期记忆：' + (stats.long_term_memory ? '开启' : '关闭（云端推荐）'),
        ];
        if (stats.long_term_memory) {
          lines.push('已记住：' + stats.memory + ' 条 · 设定 ' + stats.lore + ' 段');
        } else {
          lines.push('她只记得当前会话里聊过的内容');
        }
        wx.showModal({ title: '她的记忆', content: lines.join('\n'), showCancel: false });
      })
      .catch((err) => wx.showToast({ title: String(err.message || err), icon: 'none' }));
  },
});
