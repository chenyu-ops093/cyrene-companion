# 昔涟后端 API

把昔涟的对话能力（人设 / 工具 / 记忆 / 语音）暴露成 HTTP，供**微信小程序、H5、App** 使用。
桌面版 Streamlit（`app.py`）**不受影响**，两者共用同一个 `sessions.db` 与向量库，靠 `owner` 隔离。

> 不需要 Streamlit：这一层只依赖 `chat_service` / `session_store` / `memory_rag` / `simple_agent.agent`。

---

## 一、跑起来

**推荐：双击桌面图标「昔涟 接口版」**（`launcher/start_api.pyw`）

它会：自动挑空闲端口（8787~8796）→ 用 pythonw 静默启动 uvicorn（**没有黑框**）→
等 `/api/health` 就绪 → 自动打开浏览器。**已经在跑就只开浏览器，不会重复启动。**
关闭用桌面图标「关闭接口服务」。日志在 `logs/api.log`，进程号在 `logs/api.pid`。

要在**手机同一局域网**里访问，用 `--lan`（监听 0.0.0.0，首次会弹防火墙授权）：

```powershell
py launcher\start_api.pyw --lan      # 然后用手机访问 http://<电脑IP>:8787/
```

**命令行方式**（开发/服务器用）：

```powershell
py -m uvicorn api.main:app --port 8787        # 本机
py -m uvicorn api.main:app --host 0.0.0.0 --port 8787 --proxy-headers   # 部署
py -m api.main                                 # 等价写法
```

- 浏览器打开 `http://127.0.0.1:8787/` → **一个粉色毛玻璃的聊天页**（流式打字机 + 贴纸 + 语音朗读）
- `http://127.0.0.1:8787/docs` → **自动生成的接口文档**（写小程序前端时对着它接）

> ⚠️ 必须先让服务跑起来，直接打开 `127.0.0.1:8787` 会显示"拒绝连接"。

自检（不联网、不花额度）：

```powershell
python api_selftest.py      # 9 项：鉴权 / 会话 / 隔离 / 流式 / 资源 / 记忆
python selfcheck.py         # 21 项：整个项目的回归
```

---

## 二、鉴权

```http
POST /api/login   {"device_id": "我的手机"}
→ {"token": "…", "owner": "dev:12d52d094d563257", "expires_in": 2592000, "mode": "device"}
```

- 令牌是 HMAC 自签名（`api_secret.key`），默认 30 天有效，不需要数据库。
- 客户端两种带法都行：`Authorization: Bearer <token>` 或 `?token=<token>`（EventSource/小程序有时不方便带 header）。
- **配置了小程序凭证后**，把 `device_id` 换成 `wx.login` 拿到的 `code`，owner 就变成 `wx:<openid>`：

```powershell
$env:WECHAT_APPID="wx…"; $env:WECHAT_SECRET="…"   # 建议放到系统环境变量，不写进 .env
```

---

## 三、接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（模型、向量库状态） |
| POST | `/api/login` | 换令牌（`code` 或 `device_id`） |
| GET | `/api/sessions` | 会话列表（`?limit=&offset=` 分页；一条都没有时自动建一个） |
| POST | `/api/sessions` | 新建会话 `{title?}` |
| PATCH | `/api/sessions/{id}` | 改名 `{title}` |
| DELETE | `/api/sessions/{id}` | 删除会话（消息与阶段性总结一起删） |
| POST | `/api/sessions/{id}/clear` | **清空消息但保留会话** |
| GET | `/api/sessions/{id}/messages` | 历史消息 `?limit=50&before_id=` |
| GET | `/api/sessions/{id}/trace` | **回看执行轨迹** `?limit=50&turn_id=` |
| POST | `/api/chat` | **一轮对话**：`{text, session_id?, memory_scope?, stream?, client_id?}` |
| POST | `/api/chat/job` | **两段式（推荐给小程序）**：立刻返回 `job_id`，绕开云调用约 16 秒超时 |
| GET | `/api/chat/job/{id}` | 查任务进度/结果（客户端每秒轮询一次，顺带拿到增量文字） |
| GET | `/api/chat/stream` | SSE 版（H5 的 `EventSource` 用） |
| GET/POST | `/api/fortune` | 今日「涟漪签」（一天一签，按人+日期确定；POST 带 `session_id` 会写进对话） |
| GET/POST/DELETE | `/api/fortune/blessings` | 自己写的句子（进自己的签池） |
| GET/PUT | `/api/proactive` | 「她会主动给你留言」的开关与状态 |
| POST | `/api/proactive/check` | 打开小程序时调一次：该留就留（一天最多一条） |
| POST | `/api/profile/avatar` | 设置**自己**的头像（改不了昔涟的） |
| POST | `/api/tts` | 文字转语音 `{text}` → 返回 mp3 的**绝对 URL** |
| GET | `/api/assets/stickers` | 贴纸清单（含 `surprise → superise` 这类别名） |
| GET | `/api/assets/avatar/{key}` | 头像/logo 图片（白名单：`xilian` / `user` / `logo`） |
| GET | `/api/memories` | **列出长期记忆** `?limit=&offset=` |
| DELETE | `/api/memories/{id}` | **删除某条记忆**（归属校验，别人的删不掉） |
| GET | `/api/memory/stats` | 记忆统计（按 owner） |
| POST | `/api/memory/probe` | 检索长期记忆 `{query}`（验证"她真的记得"） |
| GET | `/static/stickers/*`、`/static/audio/*` | 静态资源 |

`memory_scope`：`shared`（默认，跨会话共享长期记忆）或 `session`（只在本会话里回忆）。

---

## 四、流式（打字机效果）

**小程序**（`wx.request({enableChunked: true})`）用 POST + NDJSON：

```js
const task = wx.request({
  url: BASE + '/api/chat', method: 'POST', enableChunked: true,
  header: {'content-type': 'application/json', Authorization: 'Bearer ' + token},
  data: {text: '你好呀', session_id: sid, stream: true},
  success() {}
});
task.onChunkReceived(res => {
  const text = new TextDecoder('utf-8').decode(new Uint8Array(res.data));
  text.split('\n').filter(Boolean).forEach(line => {
    const ev = JSON.parse(line);          // {type: start|delta|done|error}
    if (ev.type === 'delta') append(ev.text);
    if (ev.type === 'start') sid = ev.session_id;
  });
});
```

**H5** 用 SSE：`new EventSource('/api/chat/stream?text=…&token=…')`。

事件格式统一：`start`（turn_id/session_id）→ 若干 `delta`（增量文字）→ `done`（完整文字、trace、是否写入记忆）。

---

## 五、多用户隔离（怎么做的）

| 维度 | 做法 |
|---|---|
| 会话 | `sessions.owner`，所有查询都带 owner；越权读写返回 404 |
| 长期记忆 | 向量库 metadata 里的 `owner`；检索时 `where={"owner": …}` |
| 桌面版 | owner 固定为 `"local"`，**不加过滤**，行为和以前完全一样 |
| 故事设定（lore） | 全局共享，不分 owner |

**注意**：`local` 用户（桌面版）会看到所有记忆，包括 API 用户写入的。如果以后要严格隔离，
把桌面版的 `local` 也当成一个普通 owner 过滤即可（`memory_rag.recall` 已支持）。

---

## 六、接微信小程序要注意的坑

1. **HTTPS + 备案域名**：开发工具里可临时关校验；真机/体验版/正式版都要求把域名加进
   「开发设置 → 服务器域名」白名单（必须 https 且已备案）。想省掉备案可以用**微信云托管**（默认域名）。
2. **AI 类目资质**：正式上架"AI 对话"类目通常需要生成式 AI 备案/资质；只给自己用建议走**体验版**（免审核）。
3. **必须用绝对 URL**：本 API 返回的贴纸/音频地址已经是绝对地址（`request.base_url`），
   但你在 Nginx 后面要注意带上 `X-Forwarded-Proto`，否则会返回 http 地址。
4. **静态资源不要放在被 DSH 沙箱保护的目录**（就是本仓库目录）——资源管理器的图标提取读不到，
   同理小程序抓图也别让 Nginx 去读受限目录。建议生产环境把 `stickers/` 拷到独立目录或对象存储。
5. **内容安全**：正式上架前需要在服务端接 `security.msgSecCheck`（用户输入）与生成内容的审计。
6. **音频**：小程序 `InnerAudioContext` 不能直接播 base64，必须用 `/api/tts` 返回的 URL。

---

## 七、部署（生产）

```bash
# 直接跑（单进程足够，对话是 IO 密集）
uvicorn api.main:app --host 0.0.0.0 --port 8787 --workers 2
```

- 前面挂 Nginx/Caddy 做 TLS；`--proxy-headers` 让 `request.base_url` 正确。
- 数据落在 `sessions.db` + `chroma_db/`，记得定期备份这两处。
- 建议加限流（每 owner 每分钟 N 次）与用量统计——`trace.jsonl` 里已经有每轮的 token 与耗时。

---

## 八、还没做的（TODO）

- [ ] 微信凭证接入后的真实联调（`WECHAT_APPID`/`WECHAT_SECRET` 已预留）
- [ ] 内容安全检测（`msgSecCheck`）与生成内容审计
- [ ] 每 owner 限流 / 配额
- [ ] 历史消息游标翻页（`before_id` 现在是全量过滤后切片，量大了要优化）
- [ ] 把桌面版 `app.py` 的那份对话逻辑也切到 `chat_service`，消除重复实现
- [ ] WebSocket 版流式（`wx.connectSocket`，比 chunked 更稳）

> 接口层现在已经是「大脑的完整镜像」：对话、会话 CRUD + 清空、历史、轨迹、
> 记忆的统计/检索/列表/删除、贴纸、头像、语音 —— 桌面版能做的数据操作，接口版都有对应入口。
