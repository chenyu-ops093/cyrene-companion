/**
 * 图片工具：选图 → 压缩 → 转 base64；以及"换我的头像"的完整流程。
 *
 * 聊天页发图、会话页换头像都走这里，避免同样的代码写两遍。
 * 注意：头像只能改**用户自己的**，昔涟的头像没有对应的上传入口。
 */
const api = require('./api');

/** 压到 500KB 以内再转 base64（云调用的请求体越小越稳） */
function prepareImage(filePath, size, done) {
  wx.showLoading({ title: '处理图片…' });

  const readAsDataUrl = (path) => {
    wx.getFileSystemManager().readFile({
      filePath: path,
      encoding: 'base64',
      success(res) {
        wx.hideLoading();
        const b64 = res.data || '';
        if (b64.length > 2600000) {
          wx.showToast({ title: '图太大了，换一张小一点的', icon: 'none' });
          done('');
          return;
        }
        done('data:image/jpeg;base64,' + b64);
      },
      fail() {
        wx.hideLoading();
        wx.showToast({ title: '读取图片失败', icon: 'none' });
        done('');
      },
    });
  };

  if (size && size > 500 * 1024) {
    wx.compressImage({
      src: filePath,
      quality: 70,
      success: (res) => readAsDataUrl(res.tempFilePath),
      fail: () => readAsDataUrl(filePath),
    });
  } else {
    readAsDataUrl(filePath);
  }
}

/** 选一张图并处理成 data URL；用户取消时什么都不做 */
function pickImage(onReady) {
  wx.chooseMedia({
    count: 1,
    mediaType: ['image'],
    sizeType: ['compressed'],
    sourceType: ['album', 'camera'],
    success(res) {
      const file = (res.tempFiles || [])[0];
      if (!file || !file.tempFilePath) return;
      prepareImage(file.tempFilePath, file.size || 0, (dataUrl) => {
        if (dataUrl) onReady(dataUrl, file.tempFilePath);
      });
    },
    fail() {},
  });
}

/** 换我自己的头像（上传 → 成功后回调，用于刷新界面） */
function changeMyAvatar(onDone) {
  pickImage((dataUrl) => {
    wx.showLoading({ title: '上传中…' });
    api
      .uploadAvatar(dataUrl)
      .then(() => {
        wx.hideLoading();
        wx.showToast({ title: '头像换好啦~', icon: 'none' });
        if (onDone) onDone(api.avatarUrl('user'));
      })
      .catch((err) => {
        wx.hideLoading();
        wx.showToast({ title: String((err && err.message) || err), icon: 'none' });
      });
  });
}

/** 恢复默认头像 */
function resetMyAvatar(onDone) {
  api
    .resetAvatar()
    .then(() => {
      wx.showToast({ title: '已恢复默认头像', icon: 'none' });
      if (onDone) onDone(api.avatarUrl('user'));
    })
    .catch((err) => wx.showToast({ title: String((err && err.message) || err), icon: 'none' }));
}

module.exports = { prepareImage, pickImage, changeMyAvatar, resetMyAvatar };
