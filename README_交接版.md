# 昔涟 · 使用说明（交接版）

> 这份是给「拿到昔涟的人」看的。你不需要懂代码，第 1 节看完就能聊。  
> 方括号【】里是需要交接的人确认或替换的地方。  
> 如果你是「把昔涟交出去」的人，先看第 7 节，给出去之前把第 7 节删掉。

---

## 0. 她是谁

昔涟是一个**在你自己电脑上运行的陪伴型 AI**。

- 她不是真人，不是客服，也不是心理医生。
- 她有自己的生活设定：读书、种花、写日记、煮面；这些是设定和生成的，不是真实经历。
- 她会记得你说过的话，也会记错；重要的事请直接说，不要只靠她记。
- 她有自己的边界，不会什么都答应。亲密的话题她会拒绝，但不会冷冰冰地罚你。
- 她说话短、不抢聪明，有时会「呆一点」——这是设计，不是故障。

一句话：她像一个有自己的生活、愿意分一半给你的人；不是一个随叫随到、永远正确的程序。

---

## 1. 三分钟开始

### 你需要

- Windows 10 / 11
- Python 3.11–3.13（建议 3.13；安装时勾选 **Add Python to PATH**）
- 一个 OpenAI 兼容的模型 API Key（DeepSeek / MiniMax / OpenAI 都行）
- 网络：第一次启动会下载约 90MB 的中文 embedding 模型

### 步骤

1. 把整个文件夹解压到一个**路径里没有中文、没有空格**的地方，例如 `D:\xilian`。
2. 安装依赖（二选一）：
   - 双击 `安装依赖.bat`【如果你打包时做了这个文件】；
   - 或在本文件夹打开命令行，运行：
     ```powershell
     python -m pip install -r requirements_min.txt
     ```
     `requirements_min.txt` 比 `requirements.txt` 全，里面有 `fastembed`，别装漏。
3. 新建一个 `.env`（如果包里带了 `.env.example`，复制一份再改），填上你自己的 Key：
   ```ini
   OPENAI_API_KEY=你的key
   OPENAI_BASE_URL=https://api.deepseek.com/v1
   MODEL=deepseek-chat
   ```
   用 MiniMax 就改成 `MINIMAX_API_KEY=...`，`OPENAI_BASE_URL=https://api.minimaxi.com/v1`，`MODEL=MiniMax-M3`。
   **不要用别人的 Key**；`.env` 不要发给任何人。
4. 双击 `启动昔涟.bat`【如果你打包时做了这个文件】，或者运行：
   ```powershell
   python launcher/start_xilian.pyw
   ```
   它会自动找 8501–8510 里空的端口，并打开浏览器。
5. 第一次会慢几分钟（下模型）。之后就是正常的聊天界面。  
   如果打开后她不知道自己的设定（不知道翁法罗斯、哀丽秘榭），说明设定库是空的：按第 4 节跑四条 seed 命令，再重启。

> 第一次填完 Key 会**自动发一条极短的消息测试连接**；连不上会留在这一页提示，不会假装成功。  
> 如果只是网络抖动，可以点「仍然启动」，进去后在「服务与 Key」里改 Base URL / 模型名再测。

### 不想装 Python？

【按需改：这里写你提供的便携版 / 安装包下载方式；没有就删掉这一节。】

---

## 2. 第一次见面

- 她叫你「伙伴」。想换称呼，直接跟她说就行。
- 她**不记得上一个人**，也不该记得。如果她提到「自己的日子」，那是她的设定，不是别人的隐私。
- 开头不知道说什么，可以试：
  - 「你在做什么呀？」
  - 「我今天有点累。」
  - 「你记得我喜欢什么吗？」——她会老实说记不记得。
- 她不确定的时候会说「想不起来」或者反问你，这是对的，不是坏了。
- 她不会什么都答应。遇到不想聊的，直接说「这个不聊」；她会收住，但不会突然变冷。

---

## 3. 她记得什么、存在哪

| 东西 | 在哪 |
| --- | --- |
| 对话、事实、日记、收藏、总结 | `sessions.db`（以及 `-wal` / `-shm`） |
| 长期记忆（你说过的事、她的设定） | `chroma_db/` 文件夹 |
| 她的日子 / 愿望 / 一些状态 | `her_days.json`、`her_wants.json`、`*_state.json` |
| 你的资料（称呼 / 生日 / 城市 / 时区 / 自我介绍） | `user_profile.json` |
| 外观设置 / 自定义头像背景 | `ui_settings.json`、`static/user_assets/` |
| 你的 Key | `.env`（模型 / 搜索 / 天气 / 语音；都在侧边栏「服务与 Key」里改） |
| 日志 | `logs/` |

**全部在你自己电脑上**。只有聊天内容会发给你配置的模型服务商，用来生成回答。

---

## 4. 怎么删、怎么备份

> 删之前先关掉她（托盘退出，或 `python launcher/stop_xilian.pyw --silent`），不要在运行中删库；建议先按下面的「备份」做一份。

### 只想清空聊天

删除 `sessions.db`、`sessions.db-wal`、`sessions.db-shm`，重启。

注意：`sessions.db` 里不只有对话，还有事实、日记、收藏、总结，会一起清掉；`chroma_db/` 里的长期记忆还在。

### 想让她「重新开始」

1. 关掉她。
2. 删除：
   - `sessions.db*`
   - `chroma_db/`
   - `partner_life.json`
   - `promise_keys.json`、`promise_usage.json`、`promise_mentions.json`
   - `memory_recall.json`、`refusal_memo.json`
   - 各种 `*_state.json`
3. 重新铺她的设定（否则她会失去故事记忆）：
   ```powershell
   python scripts/seed/ingest_lore.py
   python scripts/seed/ingest_lines.py
   python scripts/seed/ingest_opinions.py
   python scripts/seed/ingest_principles.py
   ```
4. 重启。她会从设定重新长，不记得之前的人。

`her_days.json`、`her_wants.json` 是「她自己的日子和愿望」，想保留就留着，想彻底清就一起删。

### 备份

- 关掉她，复制 `sessions.db`、`chroma_db/`、`*.json` 到别处。
- 或者运行：
  ```powershell
  python tools/backup_her.py --out 备份目录
  ```
  注意：备份里会带 `.env`，**只给自己，别发给别人**。

### 换电脑

代码和数据一起搬。只搬代码 = 她失忆；只搬数据 = 没有程序读。

---

## 5. 想改她

| 想改什么 | 改哪里 |
| --- | --- |
| 说话方式、口癖、语气 | `style.md`（改完即生效，不用重启） |
| 你的昵称 / 称呼 / 生日 / 城市 / 时区 / 自我介绍 | 侧边栏「我的资料」；存 `user_profile.json` |
| 模型 / 联网搜索 / 天气 / 语音的 Key | 侧边栏「服务与 Key」；写在 `.env` |
| 界面主题、头像、背景、字号 | 侧边栏「外观」；设置存 `ui_settings.json`，图片存 `static/user_assets/` |
| 她的原则、底线 | `principles_core.txt` |
| 她的来历、故事设定 | `lore_self.txt`、`lore_canon.md` |
| 模型、Key、代理 | `.env` |
| 真正的大脑 | `simple_agent/`、`context_builder.py`（改前先备份） |
| 声音（可选） | `launcher/` 里的语音脚本；不装也能文字聊 |

建议每次大改前先复制一份 `sessions.db` 和 `chroma_db/`，改坏了能退回来。

---

## 6. 出问题怎么办

- **打不开 / 白屏**：先看 `logs/launcher.log`、`logs/streamlit.log`；再重启一次。
- **报错、回得很慢、说没 Key**：检查 `.env` 的 Key、余额、网络；`OPENAI_BASE_URL` 要带 `/v1`。
- **她「失忆」了**：看 `chroma_db/` 在不在；换电脑有没有把数据一起搬。
- **她不知道自己的设定**（不知道翁法罗斯、哀丽秘榭）：`chroma_db/` 是空的，按第 4 节跑四条 `scripts/seed/ingest_*.py`。
- **端口被占**：启动器会自动找 8501–8510；也可以手动：
  ```powershell
  python launcher/start_xilian.pyw --port 8509
  ```
- **第一次卡在下载模型**：需要网络；模型约 90MB，下载一次后会缓存。
- **还是不行**：【按需改：写你的联系方式 / 反馈方式】。

---

## 7. 给交接的人：给出去之前必须做

> 这一节是给「把昔涟交出去」的人看的。收的人可以跳过；给出去之前把这一节删掉。

1. **先关掉她，再复制。** 不要边跑边拷 `sessions.db`，WAL 可能没落盘。
2. **不要带**：
   - `sessions.db*`（里面有 1900+ 条对话、事实、日记、收藏）
   - `chroma_db/` 里的记忆 collection（最省事：整个 `chroma_db/` 不带，让对方按第 4 节跑 seed；或者你留一个只有设定的）
   - `partner_life.json`、`her_days.json`
   - `heavy_lines.json`（带 session 的「重话」；要么不带，要么换成通用版）
   - `ui_settings.json`、`static/user_assets/`（你的头像/背景；想让对方自己选就别带）
   - `user_profile.json`（你的称呼/生日/城市/自我介绍；绝对别带）
   - `promise_*`、`memory_recall.json`、`refusal_memo.json`
   - 各种 `*_state.json`
   - `logs/`、`backups/`、`uploads/`
   - `.env`、`api_secret.key`
3. **要带**：代码、`style.md`、`principles_core.txt`、`lore_*.txt/md`、`scripts/seed/`、`requirements_min.txt`、启动脚本。
4. **换一把新的模型 Key**，不要把你这把给出去。
5. **在交接副本里重跑一次 seed**（或者带一个「只有她自己」的 `chroma_db/`），让她有设定、没有你的记忆。
6. **跑一遍泄漏扫描**：确认包里没有 `sessions.db`、`partner_life`、`.env`、你的原话。
   【按需改：如果你写了 `make_handover.py` / 泄漏测试，把命令写在这里。】
7. **附上这份 README**，删掉第 7 节，再给对方。

> 别直接发 `dist/` 里的旧包：那是 11-05 打的，里面有旧对话；按上面重打。

---

## 8. 已知限制

- 她不是真人，不能替代现实关系或心理医生。紧急情况请找真人（120 / 当地热线）。
- 她的「自己的生活」是生成和设定的，不是真实经历。
- 记忆会出错；重要的事请直接说。
- 长期使用会产生模型费用，费用取决于你的服务商和聊天量。
- 她是虚构角色（同人设定）；公开分发或商用之前，请确认 IP 授权。

---

## 9. 一句话

她是一个有自己日子、愿意分一半给你的陪伴者；不是随叫随到、永远正确的程序。慢慢聊。
