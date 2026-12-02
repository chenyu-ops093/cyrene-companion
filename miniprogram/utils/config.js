/**
 * 后端地址配置
 *
 * 两种调用方式：
 *   1) 微信「云调用」callContainer —— 走微信内部通道，【不需要】配置服务器域名白名单（推荐）
 *   2) 普通 wx.request + 公网 HTTPS 域名 —— 需要把域名加进小程序白名单
 *      （云托管的默认域名微信不允许加白名单，所以正式用请走 1）
 *
 * 注意：贴纸、头像、语音这些【静态资源】仍然用公网域名加载 ——
 * <image> 和音频播放不受白名单限制，所以它们能正常显示。
 */
const PROD_BASE_URL = 'https://<你的云托管地址>';
const DEV_BASE_URL = 'http://10.21.217.160:8787';

module.exports = {
  // ===== 调用方式 =====
  // true  = 云调用（免白名单，手机上可用）
  // false = 普通 wx.request（需要白名单，或用电脑上的局域网地址调试）
  USE_CLOUD_CALL: true,

  // 云托管环境ID 与 服务名（来自控制台「复制小程序示例」）
  CLOUD_ENV: 'prod-d0gtbgwaxd2a118a9',
  CLOUD_SERVICE: '<你的云服务名>',

  // 静态资源基地址（贴纸/头像/语音都拼这个；<image>/音频不受白名单限制）
  BASE_URL: PROD_BASE_URL,
  DEV_BASE_URL,
  PROD_BASE_URL,

  // 后端配好 WECHAT_APPID / WECHAT_SECRET 后改成 true，就用微信身份登录
  USE_WECHAT_LOGIN: false,

  // 聊天背景图：图片放在 miniprogram/images/ 里，这里填相对路径
  // 不需要背景图就改成空字符串 ''（会回到粉色渐变）
  CHAT_BACKGROUND: '/images/chat_bg.jpg',

  // 背景图上的白色遮罩浓度（0 = 图很清楚但字难认，1 = 几乎全白）
  // 觉得背景太花、字看不清 → 调大；觉得背景太淡、想看更多图 → 调小
  CHAT_BG_DIM: 0.5,

  // 对话方式：
  //   true  = 两段式（提交任务 + 轮询）—— 云调用下**推荐**：长回答不会超时，还能逐段显示
  //   false = 一次性流式请求（response 分块）—— 快但受云调用约 16 秒超时限制
  USE_JOB_MODE: true,

  // 单条消息的字符上限（防止误粘贴超长内容）
  MAX_INPUT_CHARS: 2000,
};
