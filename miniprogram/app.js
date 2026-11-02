const api = require('./utils/api');
const { USE_CLOUD_CALL, CLOUD_ENV } = require('./utils/config');

App({
  globalData: {
    owner: '',
    sessionId: '',
    baseUrl: api.BASE_URL,
    cloudCall: USE_CLOUD_CALL,
    ready: false,
  },

  onLaunch() {
    // 用「云调用」通道时，必须先初始化云开发（不需要配置服务器域名白名单）
    if (USE_CLOUD_CALL) {
      if (wx.cloud && wx.cloud.init) {
        try {
          wx.cloud.init({ env: CLOUD_ENV, traceUser: false });
        } catch (err) {
          console.error('云开发初始化失败', err);
        }
      } else {
        console.error('当前基础库/账号不支持 wx.cloud，请改用普通模式（USE_CLOUD_CALL: false）');
      }
    }

    // 启动时先登录一次，页面里就不用各自等待了
    api
      .login()
      .then((data) => {
        this.globalData.owner = data.owner;
        this.globalData.ready = true;
      })
      .catch((err) => {
        console.error('登录失败', err);
        api.reportError('login', '/api/login', (err && err.message) || err);
      });
  },

  /** 任何没被 catch 的脚本错误：上报一条，方便在服务端定位（不记聊天内容） */
  onError(error) {
    console.error('小程序脚本错误', error);
    api.reportError('app', 'app.onError', String(error || '').slice(0, 500));
  },

  /** Promise 里没 catch 的异常 */
  onUnhandledRejection(res) {
    const reason = (res && res.reason) || res;
    const text = (reason && reason.message) || String(reason || '');
    console.error('未处理的 Promise 异常', text);
    api.reportError('promise', 'app.onUnhandledRejection', text);
  },
});
