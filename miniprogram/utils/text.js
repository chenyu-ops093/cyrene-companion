/**
 * 文本处理：把她的回答切成「文字 / 贴纸」两种片段，方便 WXML 里循环渲染。
 *
 * 例：'晚上好呀[happy] 今天也辛苦啦' →
 *   [{type:'text', v:'晚上好呀'}, {type:'img', v:'https://.../happy.png'}, {type:'text', v:' 今天也辛苦啦'}]
 *
 * 认不出来的 [xxx] 会原样保留成文字，不会出现"图片裂了"的尴尬。
 */
const api = require('./api');

const STICKER_RE = /\[([a-zA-Z_ ]+)\]/g;

function parse(text) {
  const table = api.stickerTable();
  const source = String(text === undefined || text === null ? '' : text);
  const segments = [];
  let lastIndex = 0;
  let index = 0;
  let match;

  STICKER_RE.lastIndex = 0;
  while ((match = STICKER_RE.exec(source)) !== null) {
    const raw = match[0];
    const name = match[1].toLowerCase().trim().replace(/ /g, '_');
    const code = table.aliases[name] || name;
    if (!table.codes[code]) continue; // 不是已知贴纸 → 当作普通文字

    if (match.index > lastIndex) {
      segments.push({ type: 'text', v: source.slice(lastIndex, match.index), idx: index });
      index += 1;
    }
    segments.push({ type: 'img', v: api.stickerUrlFor(code), idx: index });
    index += 1;
    lastIndex = match.index + raw.length;
  }

  if (lastIndex < source.length) {
    segments.push({ type: 'text', v: source.slice(lastIndex), idx: index });
    index += 1;
  }
  if (!segments.length) {
    segments.push({ type: 'text', v: source, idx: 0 });
  }
  return segments;
}

module.exports = { parse };
