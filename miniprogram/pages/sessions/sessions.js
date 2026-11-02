/**
 * 会话页：列出所有对话线，可新建/改名/清空/删除/切换
 */
const api = require('../../utils/api');
const imageUtil = require('../../utils/image');

Page({
  data: {
    sessions: [],
    currentId: '',
    loading: true,
    userAvatar: '',
    blessingCount: 0,
    proactiveOn: true,
  },

  onShow() {
    this.setData({ userAvatar: api.avatarUrl('user') });
    this.loadBlessings();
    this.loadProactive();
    this.load();
  },

  /** 她的留言开关 */
  loadProactive() {
    api
      .proactiveStatus()
      .then((data) => this.setData({ proactiveOn: !!(data && data.enabled) }))
      .catch(() => {});
  },

  toggleProactive(e) {
    const on = !!(e && e.detail && e.detail.value);
    api
      .setProactive(on)
      .then((data) => {
        this.setData({ proactiveOn: !!(data && data.enabled) });
        wx.showToast({ title: on ? '她会给你留言了 ♪' : '已关掉', icon: 'none' });
      })
      .catch((err) => {
        this.setData({ proactiveOn: !on });   // 失败就弹回去
        wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
      });
  },

  /** 打开情绪花圃 */
  goGarden() {
    wx.navigateTo({ url: '/pages/garden/garden' });
  },

  /** 我写过几句（显示个数字，有成就感） */
  loadBlessings() {
    api
      .listBlessings()
      .then((data) => this.setData({ blessingCount: (data && data.count) || 0 }))
      .catch(() => {});
  },

  /** 写一句涟漪：写下的会加进自己的签池 */
  writeBlessing() {
    wx.showModal({
      title: '写一句涟漪',
      editable: true,
      placeholderText: '写一句想留给自己的话…',
      confirmText: '写好了',
      success: (res) => {
        if (!res.confirm) return;
        const text = (res.content || '').trim();
        if (!text) {
          wx.showToast({ title: '还没写呢~', icon: 'none' });
          return;
        }
        api
          .addBlessing(text)
          .then((data) => {
            this.setData({ blessingCount: (data && data.count) || this.data.blessingCount + 1 });
            wx.showToast({ title: '写好啦，进了签池 ♪', icon: 'none' });
          })
          .catch((err) => wx.showToast({ title: String((err && err.message) || err), icon: 'none' }));
      },
    });
  },

  /** 换我自己的头像（改不了昔涟的） */
  changeAvatar() {
    imageUtil.changeMyAvatar((url) => this.setData({ userAvatar: url }));
  },

  resetAvatar() {
    imageUtil.resetMyAvatar((url) => this.setData({ userAvatar: url }));
  },

  /** 下拉刷新（sessions.json 里开了 enablePullDownRefresh，必须配套实现，否则会一直转圈） */
  onPullDownRefresh() {
    this.load()
      .then(() => wx.stopPullDownRefresh())
      .catch(() => wx.stopPullDownRefresh());
  },

  load() {
    this.setData({ loading: true });
    return api
      .listSessions()
      .then((data) => {
        const sessions = (data.sessions || []).map((item) => ({
          id: item.id,
          title: item.title || '未命名',
          count: item.message_count || 0,
          updated: (item.updated_at || '').slice(5, 16),
        }));
        this.setData({
          sessions,
          currentId: getApp().globalData.sessionId || (sessions[0] && sessions[0].id) || '',
          loading: false,
        });
      })
      .catch((err) => {
        this.setData({ loading: false });
        wx.showToast({ title: String(err.message || err), icon: 'none' });
      });
  },

  pick(e) {
    const id = e.currentTarget.dataset.id;
    getApp().globalData.sessionId = id;
    wx.navigateBack();
  },

  create() {
    wx.showModal({
      title: '新会话',
      editable: true,
      placeholderText: '给她起个名字（可留空）',
      success: (res) => {
        if (!res.confirm) return;
        api
          .createSession((res.content || '').trim())
          .then((data) => {
            getApp().globalData.sessionId = data.session.id;
            wx.navigateBack();
          })
          .catch((err) => wx.showToast({ title: String(err.message || err), icon: 'none' }));
      },
    });
  },

  rename(e) {
    const id = e.currentTarget.dataset.id;
    const current = this.data.sessions.filter((s) => s.id === id)[0] || {};
    wx.showModal({
      title: '重命名',
      editable: true,
      placeholderText: current.title || '',
      success: (res) => {
        if (!res.confirm) return;
        api
          .renameSession(id, (res.content || '').trim() || current.title)
          .then(() => this.load())
          .catch((err) => wx.showToast({ title: String(err.message || err), icon: 'none' }));
      },
    });
  },

  clear(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '清空消息',
      content: '清空这个会话的消息，但保留会话本身。',
      success: (res) => {
        if (!res.confirm) return;
        api
          .clearSession(id)
          .then((data) => {
            wx.showToast({ title: '已清空 ' + data.cleared + ' 条', icon: 'none' });
            this.load();
          })
          .catch((err) => wx.showToast({ title: String(err.message || err), icon: 'none' }));
      },
    });
  },

  remove(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '删除会话',
      content: '删除后这个会话的消息与总结都没了，确定吗？',
      success: (res) => {
        if (!res.confirm) return;
        api
          .deleteSession(id)
          .then(() => {
            if (getApp().globalData.sessionId === id) getApp().globalData.sessionId = '';
            this.load();
          })
          .catch((err) => wx.showToast({ title: String(err.message || err), icon: 'none' }));
      },
    });
  },
});
