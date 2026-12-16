# 昔涟（Cyrene）项目 · 详细架构文档

> 生成日期：2026-12-14。整理自 `docs/仓库结构.md`（自动生成的文件清单）+ 逐文件阅读。
> 这份文档回答四件事：**有什么文件、每个文件干什么、怎么实现的、彼此怎么连**，并在最后一节列出整理过程中发现的问题。

---

## 0. 一句话概括

一个「陪伴型人格」项目：把**角色人设 + 长期记忆 + 生活状态 + 关系状态 + 承诺账本 + 工具能力**，在一轮对话里组装成一份 prompt 喂给 LLM，让模型输出 **JSON 决策**，后端跑**工具循环**，再走**润色 → 一致性守卫 → 出口后处理**，最后把话说出来，并**落库、写记忆、做阶段性总结**。

---

## 1. 目录总览

| 目录 / 位置 | 内容 | 判断标准 |
| --- | --- | --- |
| 根目录 `*.py` | 运行时会被 import 的模块 + 入口 | 有别的模块 import 它 |
| `simple_agent/` | 决策核心（`agent.py`、`tools.py`） | 唯一子目录下的运行时模块 |
| `tools/` | 手动跑的开发/构建/导出/审计工具 | 只给人用，不给程序用 |
| `tests/` | 单元测试 | 往这里加 pytest |
| `docs/` | 文档（含本文件、仓库结构、运行原理、发布说明） | 不参与运行 |
| `scripts/eval/` `scripts/checks/` | 评测指标 / 环境体检小工具 | 回答「她有没有跑偏」「环境还正常吗」 |
| `archive/` | 跑过的一次性脚本 | 谁都不 import，别重跑 |
| `data/` | 书正文、素材等数据文件 | 运行时读 |
| `dist/` | 打包产物（不提交） | 发布用 |
| `chroma_db/` `sessions.db` 等 | 运行态数据（不提交，换机要拷） | 她的记忆 |

铁律：**不要往根目录加新的 `.py`**——先问「是她会 import，还是我手动跑」。

---

## 2. 一轮对话的完整链路（数据流）

> 三条入口**没有统一的适配层**：只有 API 走了 `chat_service.stream_turn` 这层包装，
> 桌面版和 QQ 都是自己调 `react()` 并自己写收尾（落库 / 写记忆 / 总结）。

```
入口（三选一，各自落到 react）
  ├─ app.py             Streamlit 桌面版 → 直接调 react()；落库/记忆/总结自己写
  ├─ chat_service.py    API / 小程序 → stream_turn() 包一层：
  │                       幂等检查(client_id) → 落 user 消息 → react → 收流 →
  │                       落 assistant 消息 → rag.add_memory → maybe_summarize
  │                       （收尾在 finally 里：中途断流也落已有内容）
  └─ qq_bridge.py       QQ（NapCat / OneBot）→ 直接调 react()；add_message / 记忆自己写

   ↓ 三条都落到同一个核心
simple_agent/agent.py : react(task, history, session_id, owner, image)
   1. 组装 prompt      → context_builder.ContextBuilder().build(...)
   2. 模型出 JSON 决策  → type=tool / type=final + behavior + facts + 状态标记
   3. 工具循环          → type=tool：run_tool(name, args) → Observation →
                          塞回上下文再要下一次 JSON（≤ max_steps）
   4. 出草稿/输出路径    → **按场景选**（不是固定走两段式）：
                            emotion_draft   情绪/被刺轮次：草稿直发，不二次润色
                            fast_stream     开了快速通道：直接流式（第二遍生成）
                            fact_direct     短答（≤ 阈值）：草稿直发，不润色
                            polish          长答/需润色：第二遍只改语气
                            polish_from_observations  没有 final_answer 时由观察重建
   5. 出口改写          → 见 4.2：只在**需要缓冲**的轮次里跑（引文/歌词/访客/群聊/
                          政治/承诺限频/来历/冷…）；其余轮次走"提前返回"的流式直发
   6. answer_stream    → 流式输出

   7. 生成中写回（在 react 里，返回 stream 之前或流结束时）：
        facts（_learn_facts）、记忆候选（memory_candidates）、关系称呼/拒绝（relationship）、
        承诺/天气/故事计数（_book_after_exit）
   8. 回复后写回（由入口自己完成，**不在** react 里）：
        落 messages、长期聊天记忆 rag.add_memory、阶段总结 maybe_summarize
```

**关键点：** `react` 保证不抛异常，任何一步出错都兜底返回，不会让一轮对话整体崩掉。

**已知不一致：** 桌面版与 API 的收尾（落库/记忆/总结）是两套实现，尚未统一入口。

---

## 3. 核心模块详述

### 3.1 配置与存储骨架

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `config.py` | 全局配置（被 68 处 import） | `BASE_DIR` 向上找 `config.py` 定位项目根；`env()` 读环境变量；`get_logger()`；路径常量；`long_term_memory_enabled()`。近期新增 `voice_home()`：语音环境三级回退 `XILIAN_VOICE_HOME → voice_env/ → None`，不硬编码本机绝对路径 |
| `json_store.py` | JSON 状态文件统一读写（24 处 import） | 原子写 + 备份回退 + 跨进程锁的「读-改-写」，是几乎所有 `*_state.json` 的地基 |
| `session_store.py` | 会话/消息持久化（34 处 import） | SQLite 存 messages/sessions；`get_messages`、`add_message`、`owns`（归属校验）、`auto_title`、`find_reply_for_client_id`（幂等去重） |
| `text_utils.py` | 文本工具 | 贴纸暗号 `[wink]`、思考块过滤、模型输出解析、TTS 文本清洗 |
| `trace_log.py` | 每轮执行轨迹 | `new_turn_id()`、`log_event()`、`bind_turn()`（让所有日志自动带会话/归属） |

### 3.2 上下文构建（把“她是谁 + 她知道什么”拼成 prompt）

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `context_builder.py`（1821 行） | 上下文构建中枢 | 把 `system + style_card + her_identity + fact_attribution + behavior_space + partner_profile/facts + 检索到的记忆(lore/reading/…) + 生活卡片 + 承诺 + 偏好 + 天气/童年节制 + history + task` 拼成完整 prompt。记忆注入是「稳定前缀 + 易变尾」两段式，`PROMPT_HISTORY_SLICE` 决定短期历史窗口 |
| `voice_samples.py` | 语气范本 | 从 `lore_lines.md` 挑原台词**按会话轮换**（同一会话稳定、换会话换一组），避免固定 5 句变成新口癖，同时保住供应商前缀缓存 |
| `inject_dedupe.py` | 注入去重 | 用向量比较重复度，决定某个块要不要重复注入（3 小时窗口） |

### 3.3 记忆系统（三层）

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `memory_rag.py`（883 行） | 长期记忆（向量库） | ChromaDB `PersistentClient`，集合 `xilian_memory / xilian_lore / xilian_recollection / xilian_opinion / xilian_lines / xilian_principle / xilian_reading / xilian_book`。写入带 `category/source/confidence/importance/status` 元数据；检索时**先过滤**（status=active、source 白名单、confidence≥0.75、距离闸门 + 词重叠兜底），再把「昔涟：」那半截压成 ≤18 字大意（`_digest_doc`），避免旧措辞被当范本 |
| `zh_embedding.py` | 中文向量 | fastembed + `BAAI/bge-small-zh-v1.5`，HF_ENDPOINT 指向 hf-mirror |
| `semantic.py` | 语义相似度 | 用 zh_embedding 算向量 + 磁盘缓存 `semantic_cache.json`；`similar()/best()` |
| `summary_manager.py` | 中期记忆 | 若干轮对话压缩成一段总结，后续注入（`maybe_summarize`） |
| `memory_recall.py` | 记忆回访 | 她主动想起「你前阵子说过的事」 |
| `memory_candidates.py`（305 行） | 记忆候选待审 | 模型提的 `memory_candidates` 先进 `pending`；`auto_decide` 按规则自动判：`user_explicit` 且非当天事→入库、`shared_experience` 且重要度≥4→入库、`user_inferred`→丢弃、其余留 7 天过期。`approve` 写入向量库带全元数据 |
| `memory_admin.py` | 记忆管理动作层 | 列/删一条/清空长期记忆（清空前先备份） |
| `recall_tool.py` | 主动多找记忆 | 她想深挖时调用的工具 |
| `fact_*.py`（多文件） | 伙伴事实体系 | `facts_apply`（带冲突保护）、`fact_conflict`/`fact_judge`（他说粉色她说蓝色→先问不覆盖）、`fact_age`（新鲜度）、`fact_sweep`（每 N 轮补记）、`fact_merge`/`fact_settle`/`fact_touch`/`fact_topic` |

### 3.4 人格 / 边界 / 意图

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `her_ontology.py` | 她的本体论（“呼唤→应答”） | 三层：`SHORT`（常驻事实+分寸）、`STORY`（讲来处，一个会话最多一次）、`SELF_REVEAL`（为什么在这里，一次）。用**故事**而不是规则写，避免她复述规则 |
| `persona.py` | 润色层的唯一人格来源 | 身份来自 her_ontology、关系来自 relationship、状态来自 cold_mood/tired，优先级 `事实与安全 > 关系与边界 > 人格与原则 > 语气与长度`。`polish_rules` 写死「只改语气不改内容、不新增设定/承诺、不编数字」 |
| `consistency.py` | 出口一致性守卫 | 只查四件事：禁词（专属/灵魂伴侣/主人/走过三千万世）、拒绝被软化、冷/倦被补♪、空终稿。命中→退回草稿 |
| `boundary.py` | 越界识别 | 默认只计数不抢答 |
| `care_tier.py` | 伤情分级 | 别把情侣打闹当作家暴 |
| `crisis.py` / `crisis_state.py` | 危机处理 | 分级 + 分句发 + 像人；「不想活」后待确认状态 |
| `intents.py` | 承诺/未完成的事 | 到期提醒，影响她读什么做什么 |
| `lyrics.py` / `lyric_guard.py` | 歌词库 + 复述兜底 | 歌词存文本照着说；复述原文时换成“老实说不知道”（幂等） |
| `safety.py` / `stream_guard.py` / `topic_mute.py` | 防护 | 政治硬防护；边流边过滤；话题消音 |
| `guest_mode.py` | 访客模式 | 对非伙伴不谈伙伴的事 |
| `ask_once.py` | 去重提问 | 同一个问题别问第二遍 |
| `refusal_memo.py` | 拒绝记忆 | 刚拒绝过的下一轮别翻转 |
| `soft_ok.py` / `shape.py` / `density.py` | 表达控制 | 轻拒绝许可 / 每轮只给一条限制 / 空话落地 |

### 3.5 关系状态机

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `relationship.py`（406 行） | 关系慢变状态 | 存 `relationship_state.json`（按 owner 分）：`stage`（stranger/acquaintance/companion/close）、`since`、`names`（he_calls_her / she_calls_him / **pending / refused / accepted**）、`evidence`。只升不降、一次一级、升级 7 天冷却；他改口→记 pending 不自动答应；她拒绝→记 refused，之后每轮都记得“还没答应”。默认：本地主人 companion、`qq_` 前缀 stranger |

### 3.6 她的生活与情绪（“她有自己的一天”）

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `her_day.py` | 她的日子卡片 | 每天生成一张：读了什么、心情、想说的话；6 小时刷新；只挑一件小事 |
| `her_life.py` | 每日生活设定 | 三餐 + 小事 + 天气感受，幂等；晚饭 18 点后懒更新；小事和天气已改成**确定性来源** |
| `her_weather.py` | 她那边今天的天气 | 按「日期 + 地点」哈希确定性抽取，**按季节加权**（雪只在 12/1/2 月、大雨只 6~8 月）；不取用户所在城市 |
| `her_things.py` | 今天做的小事 | 从 `her_small_things.json`（68 条按天气 tag 分类）抽 1 条天气匹配 + 1 条不分天气，30 天不重复，不跨天气 |
| `her_prefs.py` | 她的偏好 | 粉色/安静小镇/肖邦夜曲/薄荷绿萝… 被问“喜欢什么”才注入，只答问的那项 |
| `lore_timeline.py` | 剧情时间表 | 3.4→3.7 按序，问“后来/再见面/结局”以最新为准；**不报版本号** |
| `story_log.py` | 童年故事只讲一次 | 讲过记 14 天，期间提示“别再主动提” |
| `weather_mute.py` | 天气别当口头禅 | 24h 内提 ≥2 次提示、≥4 次禁主动提 |
| `her_wants.py` | 她想做的事/没想明白的 | 她自己冒出的念头 |
| `diary.py` / `journal.py` / `timeline.py` | 日记/情绪花圃+纪念日/成长年表 | 周记 + 特写；时间线把日记里程碑事实汇总 |
| `companion.py` / `deliberate.py` | 主动关心 + 要不要开口 | 早安晚安久没说话；`decide` 三态（speak/wait/silence）11 条判定顺序，写 `logs/deliberation.jsonl` 可解释 |
| `proactive.py` | 隔空留言 | 打开才看到 |
| `curiosity.py` / `care_hints.py` / `fortune.py` / `focus.py` / `callback.py` / `her_recall.py` / `want_sweep.py` | 逛一逛/关心提示/涟漪签/番茄钟/回忆/主动想起/扫想记的 |

### 3.7 承诺体系（多条防线）

> **目前有两套并存**：本节主要描述 `promise_ledger`（"答应过他的事"的账）；
> 另一套 `intents`（旧表 `intents`，管她自己的未完成事项：到期提醒 + 影响她看什么做什么）
> 也在跑，职责有重叠，尚未合并 —— 见第 6 节待办。

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `promise_ledger.py`（389 行） | 承诺台账 v2 | SQLite `promises` 表：`kind`（once/conditional）、`condition`、`due_at`、`mentions`。**once** 7 天没做提示“要么讲要么算了”、14 天自动 `lapsed`；**conditional**（等读完…）不算欠账、最多 3 天提一次；读书类条件承诺直接不记账；同类（讲/唱/去/给）只提醒一次；文本先剥应答外壳、>40 字或带破折号/冒号不算承诺 |
| `promise_settle2.py` | 结账增强 | 回复里真讲了（话题对上 + 不是“等会儿讲”）→ 结掉；他说“听完了/谢谢”→ 结最近一条 |
| `promise_cleanup.py` / `promise_dedupe.py` / `promise_limit.py` | 清理/去重/限频 | 过期收掉；同义合并；自动提起每天最多 2 次 |

### 3.8 读书 / 媒体 / 搜索

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `bookshelf.py`（899 行） | 她会读书 | 全书分章（`books_index.json` + `data/books/<id>/chNNN.txt` 正文）、每次读一章、写笔记、记进度；`current_book()` 选“未读完里最近读过的”；`auto_read_tick()` 每天 21 点后自动读一章；`passage(book_id, idx)` 只读取原文供“念书”用 |
| `book_ask.py` | 读完后问他一句 | 不推送，只在她本来要说话那轮顺带 |
| `file_reader.py` / `doc_digest.py` / `web_read.py` / `web_search.py` | 读文件/读文档/读网页/搜索 | 白名单、不信任包裹、每日预算 |
| `image_ocr.py` / `image_prep.py` / `media.py` / `see_image.py` | 识图 | OCR + 预处理 + 落盘 + 描述 |
| `video_text.py` / `video_summary.py` | 视频→文字 | 语音转写，边读边总结 |
| `music_ear.py` / `music_url.py` / `bili_fetch.py` / `bocha_curl.py` | 听歌/取数 | 音频情绪化；B 站 412 风控、博查 curl 兜底 |

### 3.9 语音

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `voice_server.py` / `tts_local.py` / `tts.py` / `asr_worker.py` | 本地 TTS / 云端 TTS / ASR | `voice_server.py` 是 GPT-SoVITS 服务；`tts_local` 是客户端；语音环境路径走 `config.voice_home()` 三级回退 |

### 3.10 入口与服务层

| 文件 | 职责 | 实现要点 |
| --- | --- | --- |
| `app.py`（2062 行） | Streamlit 桌面版 | 主流程过程式代码；UI 拆到 `ui/`、`ui_styles.py` |
| `chat_service.py`（335 行） | 后端/小程序服务层 | `stream_turn` 生成器：图片落盘 → 幂等检查（client_id 去重）→ 落用户消息 → `react` → 收流 → 落 assistant 消息 → 写记忆 → 总结。`_worth_remembering` 过滤废话 |
| `qq_bridge.py`（747 行） | QQ 桥 | NapCat/OneBot 反向 HTTP；群聊带 `【现在跟你说话的：{name}】`；`_repeat_info` 重复句降权 |
| `api/`、`miniprogram/` | 后端 API + 小程序 | 独立子项目 |

### 3.11 工具（给她调用的能力）

`simple_agent/tools.py` 是工具注册表：`get_time / calculator / get_weather / read_file / search_web / search_music / search_video / start_focus / listen_music / read_book_passage / list_book_shelf` 等共 19 个。**工具采用白名单，只执行表内的函数，模型不能指定任意函数名**；其中 **16 个配置了 `input_model`，执行前做 Pydantic 参数校验**；`decode_text`、`search_video`、`list_book_shelf` 这 3 个还没有完整参数模型（见第 6 节待办）。

### 3.12 打包 / 发布 / 体检

| 文件 | 职责 |
| --- | --- |
| `tools/make_release.py` | 最小发布包（glob 根 .py + JUNK_PY_PREFIX 排除 + 清空种子数据） |
| `tools/make_offline.py` | 离线包（python-build-standalone + uv pip + 预下载模型） |
| `tools/clean_offline.py` | 删 pyc/pdb/exe、强删任何 `.env`、重打 zip |
| `tools/scan_package.py` | 发布前隐私扫描（密钥形状 + 私有路径 + QQ 号正则） |
| `tools/_pack_common.py` | **原子写 + sha256 自检 + dry-run**（三处打包脚本共用） |
| `tools/verify_install.py` / `tools/release_check.py` / `tools/audit_*.py` / `tools/memory_review.py` | 安装校验 / 发布前检查 / 审计 / 记忆候选审核 |
| `check.py`（339 行）/ `selfcheck.py`（1712 行） | 整仓体检：语法、名字检查、核心导入、单元测试、离线自检 72 项 |

---

## 4. 关键机制深入（挑最核心的讲）

### 4.1 决策 JSON 结构

模型每轮输出的 JSON 归一化后是：

```json
{"type":"tool","tool":"…","args":{…}}   // 或
{"type":"final","behavior":"share","answer":"…",
 "facts":{…}, "want":{…}, "flirt":true, "sting":{…},
 "cold":true, "tired":true, "safety":{…},
 "promise_progress":50, "need":"story", "memory_candidates":[…]}
```

`_normalize_decision` 兼容 `action/kind/role/tool_name/content/text` 等写法。`behavior` 是六选一：`answer / comfort / share / tease / extend / observe`，非法值退回 `answer` 并记 `behavior_invalid`。

### 4.2 输出阶段的多道守卫（不是一条线）

守卫不是集中在单一出口，而是**由多个输出阶段共同负责**：

| 阶段 | 负责什么 | 覆盖范围 |
| --- | --- | --- |
| 决策后、分支前 | `version_scrub` / `time_word_fix` / `somber_trim` / `childhood_trim` / `empty_promise_trim` / `recall_repair` / 表情剥离 | 所有路径 |
| 缓冲出口流水线（`_need_buf`） | `care_trim` / `lyric_guard` / `quote_guard` / `guest_scrub` / `lore_clean` / `political` / `next_lines` / `cold_rewrite` / `lyrics_fixup`、`topic_mute` | 仅"需要缓冲"的轮次（引文/歌词/访客/群聊/政治/承诺限频/来历/冷…） |
| 润色后 | `consistency.apply`（拒绝被软化 / 冷被补♪ / 禁词 / 空终稿 → 退回草稿） | 走了润色、用工具、冷/倦、问称呼、话里带拒绝词等"有风险"的轮次 |

**覆盖范围**：`_need_buffer` 和 `_consistency_risky` 都为假时，会走"提前返回"的流式直发，绕过缓冲流水线。**已修（2026-12-16）**：草稿里只要出现待核对的引文（6~80 字，三种引号都算），就强制缓冲（`_quote_needs_buffer`），普通轮次不会再绕过引文核对。仍未覆盖的一条：`fast_stream` 快速通道（默认关）没有草稿可预检，引文核对仍可能漏。

一句"两段式"不能概括全部：润色是**可选**的，短答（`fact_direct`）、情绪轮（`emotion_draft`）、
快速通道（`fast_stream`）都不经过第二遍。

### 4.3 记忆三层 + 候选审核

```
短期 history（最近 12 轮，PROMPT_HISTORY_SLICE）
中期 summary（summary_manager 压缩）
长期 chroma（memory_rag 检索 + 过滤 + 大意压缩）
```

模型提的候选走 `memory_candidates`：**推测 ≠ 事实**，`user_inferred` 置信度被压到 ≤0.6 且不自动入库。

**写入分两处，别混**：

```
回复后（入口收尾）：  messages 落库、长期聊天记忆 rag.add_memory、阶段总结 maybe_summarize
生成中（react 里）：  facts（_learn_facts）、记忆候选（memory_candidates）、
                      关系称呼/拒绝（relationship）、承诺/天气/故事计数（_book_after_exit）
```

### 4.4 多用户隔离

所有持久化读写都带 `owner`：桌面版 `local`、小程序 `wx:<openid>`、群聊 `qq_…`。`session_store.owns` 校验归属，`react` 里测试会话强制 `owner=test:…` 避免污染真实记忆。

### 4.5 重复抑制（已知的全套）

```
字面重复      heavy 抽屉字面去重 + semantic 语义去重（只对承诺类）
童年故事      story_log（14 天）+ 出口硬过滤
天气口头禅    weather_mute（24h 计数）
同类承诺      promise_ledger 同类合并
同一问题      ask_once（3 天）
同一话题      topic_mute
同一句子骨架  her_tic / prop_repeat
章节号/版本号 版本号 scrub + 章节口径
```

---

## 5. 数据存储清单

| 文件/目录 | 内容 | 是否入 git |
| --- | --- | --- |
| `.env` | API 密钥（不入库） | 否 |
| `.env.example` | 密钥模板（占位符） | 是 |
| `sessions.db` | 会话/消息/事实/承诺/记忆候选（SQLite） | 否 |
| `chroma_db/` | 长期记忆向量库 | 否 |
| `her_days.json` | 她的日子卡片 | 否 |
| `her_days.json` → `her_small_things.json` | 生活素材池（68 条） | 是 |
| `heavy_lines.json` | 重话抽屉（她的名句） | 否 |
| `her_wants.json` | 她想做的事 | 否 |
| `books_index.json` + `data/books/` | 书的分章索引 + 正文 | 正文否 |
| `relationship_state.json` / `ontology_state.json` | 关系/本体状态 | 否 |
| `story_log.json` / `weather_mute.json` | 童年/天气计数 | 否（gitignore） |
| `voice_ref/` | 她的声音样本 | 否 |
| `backups/` | 各类备份 | 否 |

---

## 6. 整理过程中发现的问题

以下是我一边整理一边核对出来的，**有些是已知待办，有些是这次新确认的**。

### P0 · 会造成事实性错误

1. **`read_book_passage` 的默认章号写错**（`simple_agent/tools.py`）
   docstring 写“不传则取最近读到的那章”，签名默认 `idx=1`——不传会去念第 1 章，而不是正在读的那章。应改 `idx: int | None = None`，透传到 `bookshelf.passage(…, None)`。

2. **`bookshelf.passage` 不限制“只能读读过的章”**
   当前能读任意章号（包括没读到的）。她可以“念”一段她还没读到的地方。要么允许（当作正在读），要么明确拦下 `not_read`。

3. **“空指代承诺”仍会带出**（本会话已确认）
   她仍会冒出“上次答应过要慢慢讲给你听的那件事”，但台账里根本没有这条 open 承诺，追问后她现编一句再宣布“不算欠你了”，且这句话又被 `detect()` 当成新承诺记成 `#678`。根因：结账句“讲完了/不算欠”被听成立账。建议在 `detect/add` 里排除结账语气。

### P1 · 会造成体验问题

4. **`app.py` 主流程仍是 2062 行过程式代码**
   `docs/仓库结构.md` 已知待办里写明：要再拆得先理清 `st.session_state` 全局状态。目前只有 5 组自包含函数搬到了 `ui/`。

5. **`docs/_inventory.md` 等旧文档路径已过时**
   仓库结构文档已提示以 `docs/仓库结构.md` 为准，但旧文档仍在，可能误导。

6. **长对话里“记性”仍偏最后一轮**
   第 10 题实测 3 次、2 次只答最近一句。`recall_check` 块已把他自述列出，但模型仍偏末尾。行为层偏置，清单按不住，可能需要更硬的策略。

### P2 · 结构性隐患

7. **`JUNK_PY_PREFIX` 是黑名单**（CodeAF 审计也指出）
   打包用 `glob("*.py")` 全收 + 前缀黑名单排除。新写一个“该排除却忘了加前缀”的脚本会被误打进发布包。建议反过来：白名单收根目录 import 到的模块，或加一道“打包后扫 dist 里有无一次性脚本名”的自检。

8. **`make_offline.py` 的 `PINNED` 是死代码**
   实际安装用 `-r requirements_min.txt`，`PINNED` 未被使用，是陈旧注释/死代码，与 `requirements_min.txt` 两处维护会漂移。

9. **`requirements_min.txt` 与真实 import 无一致性校验**
   新增第三方依赖可能漏写。`verify_install.py` 只查依赖/env，不查“import 到的包是否都在清单里”。

10. **`tools/qq_*.py` 仍硬编码 `D:\XilianQQ\NapCat`**
    语音路径已改三级回退，QQ 那套还没改（`qq_status.py:30`、`qq_up.py:29`、`qq_watchdog.py:46`）。CodeAF 第 3 步尚未做。

11. **`_analysis/xilian_audit/` 含一个 DSH session UUID**
    目录已在 gitignore、不入库，但里面有本机唯一标识。优先级低。

### P3 · 数据/口径

12. **`heavy_lines.json` 仍是“原句注入”**
    删掉 7 条“读完再讲”后，下一句口头禅还会从这个抽屉长出来（自我复制循环）。结构性修法是把“贴原句”改成“只给意思”。本次只做了删条 + 出口过滤，没动抽屉注入方式。

13. **过期的 `facts` 没人清**
    `local::近期安排 = 等会要去上课`（12-08）还挂在 open。`fact_age` 有新鲜度但似乎没落实到定期清扫。

14. **书的分部章节号容易混**
    `小王子三部曲` 第 19 章标题是“风沙星辰 (6)”，她曾把“第6章”和“整本第6章”混说。已加口径提示，但 `books_index` 的章标题本身带 `(N)`，仍是易混点。

### 6.1 · 2026-12-16 复核（评审带出的代码侧待办）

1. **（优先排查）流式提前返回会不会绕过一致性/引文检查 —— 已确认，也修了**
   不需要缓冲、也没有一致性风险的普通轮次会走"提前返回"的流式直发，绕过 `quote_guard`、
   `care_trim` 等缓冲流水线：普通闲聊里若有"书里没收录的「引文」"，这一步拦不到
   （问"原句/引号/歌词"时会触发缓冲，所以只有不触发关键词的轮次会漏）。
   已修：草稿里只要出现待核对的引文，就强制缓冲（`_quote_needs_buffer`），
   加在 `_need_buffer` 与 `_need_buf` 两个门上；补了 `tests/test_quote_gate.py`（5 条）。
   仍未覆盖：`fast_stream`（默认关）没有草稿可预检。

2. **逐步统一入口**：桌面版 `app.py` 与 API `chat_service` 的收尾各写一套
   （落库 / 记忆 / 总结），行为已经有分叉（见第 2 节）。

3. **补齐校验**：给没有 `input_model` 的 3 个工具（`decode_text` / `search_video` /
   `list_book_shelf`）补参数模型。

4. **长期整理**：`promise_ledger` 与 `intents` 两套承诺生命周期的职责合并或明确分工。

---

## 7. 怎么验证 / 怎么体检

```powershell
python check.py                # 一条命令：语法 + 名字检查 + 核心导入 + 单元测试 + 离线自检 72 项
python tools/gen_structure.py  # 重新生成 docs/仓库结构.md
python -m unittest discover tests   # 单独跑测试
```

> 换电脑前一定要拷走：`.env`、`sessions.db`、`chroma_db/`、`her_days.json`、`heavy_lines.json`、`books_index.json`、`voice_ref/`——否则她会失忆、没有声音、忘了进度。
