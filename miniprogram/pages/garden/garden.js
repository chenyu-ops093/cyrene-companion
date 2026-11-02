/**
 * 情绪花圃 + 纪念日
 * - 每天种一朵心情花（同一人同一天只有一朵，重选会覆盖）
 * - 花圃里能看最近 30 天，长按看当天备注
 * - 纪念日：自动有「第一次和你说话」，也可以自己记
 */
const api = require('../../utils/api');

const REPEAT_TEXT = { yearly: '每年', monthly: '每月', none: '仅当天', auto: '自动' };

Page({
  data: {
    options: [],
    today: null,
    todayReply: '',
    picking: false,
    days: [],
    total: 0,
    weekText: '',
    milestones: [],
  },

  onShow() {
    this.load();
  },

  load() {
    return Promise.all([api.garden(30), api.listMilestones()])
      .then(([garden, milestones]) => {
        const options = (garden && garden.options) || [];
        const nameOf = {};
        options.forEach((item) => {
          nameOf[item.key] = item.name;
        });

        const days = ((garden && garden.days) || []).map((item) => ({
          day: item.day,
          emoji: item.emoji,
          name: item.name,
          note: item.note,
          label: (item.day || '').slice(5),
        }));

        const week = (garden && garden.week) || {};
        const weekText = Object.keys(week)
          .map((key) => (nameOf[key] || key) + ' ' + week[key] + ' 天')
          .join('、');

        const items = ((milestones && milestones.items) || []).map((item) => ({
          id: item.id,
          title: item.title,
          day: item.day,
          days: item.days,
          repeat: item.repeat,
          auto: !!item.auto,
          repeatText: REPEAT_TEXT[item.repeat] || '',
        }));

        this.setData({
          options,
          today: (garden && garden.today) || null,
          days,
          total: (garden && garden.total) || 0,
          weekText,
          milestones: items,
          picking: !!garden && !garden.today,
        });
      })
      .catch((err) => {
        wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
      });
  },

  startPick() {
    this.setData({ picking: true });
  },

  /** 种下今天的花 */
  onPick(e) {
    const key = e.currentTarget.dataset.key;
    if (!key) return;
    wx.showLoading({ title: '种下…' });
    api
      .plantMood(key)
      .then((data) => {
        wx.hideLoading();
        if (!data || !data.ok) {
          wx.showToast({ title: String((data && data.error) || '没种下去'), icon: 'none' });
          return;
        }
        this.setData({
          picking: false,
          todayReply: data.reply || '',
          today: {
            day: data.day,
            mood: data.mood,
            name: data.name,
            emoji: data.emoji,
            meaning: data.meaning,
            note: '',
          },
        });
        this.load();
      })
      .catch((err) => {
        wx.hideLoading();
        wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
      });
  },

  /** 点花圃里的一天：有备注就显示出来 */
  showNote(e) {
    const index = e.currentTarget.dataset.index;
    const item = this.data.days[index];
    if (!item) return;
    wx.showModal({
      title: item.day + ' · ' + item.name,
      content: item.note ? '「' + item.note + '」' : '这一天只种了花，没有写备注',
      showCancel: false,
      confirmText: '好',
    });
  },

  /** 记一个纪念日 */
  addMilestone() {
    wx.showModal({
      title: '记住今天',
      editable: true,
      placeholderText: '今天发生了什么？（例如：第一次跑通代码）',
      success: (res) => {
        if (!res.confirm) return;
        const title = (res.content || '').trim();
        if (!title) {
          wx.showToast({ title: '还没写呢~', icon: 'none' });
          return;
        }
        wx.showActionSheet({
          itemList: ['每年都提醒', '每月都提醒', '只在今天提醒'],
          success: (pick) => {
            const repeat = ['yearly', 'monthly', 'none'][pick.tapIndex] || 'none';
            api
              .addMilestone(title, repeat)
              .then(() => {
                wx.showToast({ title: '记住啦 ♪', icon: 'none' });
                this.load();
              })
              .catch((err) => wx.showToast({ title: String((err && err.message) || err), icon: 'none' }));
          },
          fail: () => {},
        });
      },
    });
  },

  /** 长按删除（自动那条不给删） */
  removeMilestone(e) {
    const item = this.data.milestones[e.currentTarget.dataset.index];
    if (!item) return;
    if (item.auto) {
      wx.showToast({ title: '这条是自动算的，删不掉哦', icon: 'none' });
      return;
    }
    wx.showModal({
      title: '删掉这个纪念日？',
      content: item.title + '（' + item.day + '）',
      success: (res) => {
        if (!res.confirm) return;
        api
          .deleteMilestone(item.id)
          .then(() => {
            wx.showToast({ title: '已删除', icon: 'none' });
            this.load();
          })
          .catch((err) => wx.showToast({ title: String((err && err.message) || err), icon: 'none' }));
      },
    });
  },
});
