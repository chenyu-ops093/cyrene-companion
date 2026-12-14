> ⚠️ 本文档已过时（2026-12-14 起）。以 docs/仓库结构.md 与 docs/README_详细架构.md 为准。

# 项目盘点（自动生成，供写文档用）

## 一、顶层目录

| 目录 | 文件数 | 大小 |
|---|---|---|
| _acl_reports/ | 1 | 0.0 MB |
| _avatar_final/ | 1 | 0.2 MB |
| _avatar_work2/ | 2 | 1.1 MB |
| api/ | 8 | 0.1 MB |
| audio_cache/ | 14 | 5.7 MB |
| books/ | 2 | 5.4 MB |
| data/ | 100 | 15.9 MB |
| docs/ | 42 | 0.6 MB |
| launcher/ | 36 | 1.3 MB |
| letters to cyrene/ | 6 | 4.6 MB |
| logs/ | 58 | 1.9 MB |
| lore_inbox/ | 5 | 0.1 MB |
| lyrics/ | 4 | 0.0 MB |
| miniprogram/ | 26 | 0.4 MB |
| simple_agent/ | 3 | 0.1 MB |
| static/ | 31 | 2.3 MB |
| static_api/ | 80 | 2.4 MB |
| stickers/ | 24 | 4.1 MB |
| test_sandbox_db/ | 5 | 0.3 MB |
| tts_local_cache/ | 13 | 5.1 MB |
| voice_models/ | 0 | 0.0 MB |
| voice_tools/ | 17 | 0.1 MB |

## 二、顶层文件

| 文件 | 大小 | 说明 |
|---|---|---|
| _who_test.py | 1 KB | 测"识别人物"：给她几张图，看她认不认得出。 |
| api_secret.key | 0 KB |  |
| api_selftest.py | 31 KB | 后端 API 的离线自检：不联网、不调用大模型，验证接口与多用户隔离。 |
| app.py | 83 KB | 与昔涟的频道 —— Streamlit 入口（多会话版）。 |
| app.py.sidebar.bak | 62 KB |  |
| app_window.pid | 0 KB |  |
| asr_worker.py | 3 KB | ASR 工人：把 wav 转成文字（用 GPT-SoVITS 的 venv 跑，那里有 funasr）。 |
| assets_build.py | 5 KB | 生成全套图标与背景（从两张原图派生）。 |
| assets_candidates.py | 2 KB | 从 keyart 里裁出头像候选（立绘感）。 |
| avatar_preview.jpg | 125 KB |  |
| background.jpg | 137 KB |  |
| background_old.png | 102 KB |  |
| bili_cookie_from_browser.py | 5 KB | 从浏览器（Edge/Chrome）的 cookie 库里自动抠出 B 站 SESSDATA，写进 .env。 |
| bili_login_check.py | 2 KB | 检查 B 站登录（SESSDATA）有没有生效：能拿到昵称就说明登录成功。 |
| bili_login_gui.py | 3 KB | 用「临时 Edge 窗口 + 调试协议」拿 B 站 SESSDATA（不用关浏览器、不用 F12）。 |
| bocha_curl.py | 3 KB | 博查搜索的 curl 兜底（Python 的 SSL 栈连不上这个域名，curl 可以）。 |
| books_index.json | 21 KB |  |
| books_index.json.bak | 21 KB |  |
| bookshelf.py | 25 KB | 她会读书：全书分章、每次读一章、写笔记、记住进度。 |
| boundary.py | 4 KB | 边界：被辱骂 / 被性侮辱时，用脚本回，不交给模型（幂等）。 |
| build_free.py | 6 KB | 打包「免安装版」：自带 Python 运行时，解压即可双击启动，不用装任何东西。 |
| build_portable.py | 13 KB | 打包「昔涟 · 最小版」：无语音、无 QQ、无你的记忆、不含任何密钥。 |
| callback.py | 3 KB | 记忆回溯：从旧对话里挑一句，让她自然地"想起来"。 |
| callback_state.json | 2 KB |  |
| callback_state.json.bak | 2 KB |  |
| chat_cli.py | 9 KB | 在终端里和昔涟聊天（不需要浏览器、不需要 Streamlit）。 |
| chat_history.json | 3 KB |  |
| chat_service.py | 11 KB | 一轮对话的服务层：把「写库 → react → 落记忆 → 阶段性总结」串起来，且不依赖任何 UI。 |
| check_principles.py | 2 KB | 核对 docs/她的取舍原则_v1.md 里每条「依据」是否真能在材料里找到。 |
| companion.py | 17 KB | 她的主动关心：久没说话 / 早安 / 晚安 时，她主动说一句话。 |
| companion_state.json | 1 KB |  |
| companion_state.json.bak | 1 KB |  |
| companion_state.json.lock | 0 KB |  |
| config.py | 10 KB | 全局配置：路径、环境变量、运行环境判定、安全的 JSON 读写、日志。 |
| context_builder.py | 39 KB | 上下文构建：把人设、中期总结、长期记忆、短期历史、工具观察、当前任务拼成 prompt。 |
| continuity_metrics.py | 6 KB | 连续性指标（离线，不调模型）：重复率 / 主动提起率 / 长度分布。 |
| continuity_replay.py | 3 KB | 多轮剧本回放：测"连续性"（二值判据，不调 judge）。 |
| curiosity.py | 22 KB | 她自己的"逛一逛"：按她自己的兴趣找一篇值得分享的文章。 |
| curiosity_items.json | 30 KB |  |
| curiosity_items.json.bak | 29 KB |  |
| curiosity_state.json | 5 KB |  |
| curiosity_state.json.bak | 5 KB |  |
| diary.py | 11 KB | 她的日记：一周一篇「周记」，加上「值得留下的那一天」的特写。 |
| Dockerfile | 1 KB |  |
| eval_cases.json | 6 KB |  |
| eval_report.json | 8 KB |  |
| export_cards.py | 4 KB | 把她所有的卡片导出成一份可读的 Markdown（给人看，不是给模型看）。 |
| export_character_cards.py | 14 KB | 导出《昔涟 · 角色卡全集》——给**人**看和改的说明书。 |
| facts.json.example | 2 KB |  |
| favicon.png | 98 KB |  |
| file_reader.py | 11 KB | 把"伙伴电脑上的文件"读成文字，交给昔涟看。 |
| fix_principles_blocks.py | 3 KB | 按伙伴最新口径重写第 1 / 22 / 23 / 25 条。 |
| fix_principles_evidence.py | 1 KB | 把 7 条「出处对不上」的依据改标为〔伙伴口述口径〕，并输出分组清单。 |
| focus.py | 6 KB | 轻量专注（番茄钟）：她陪你安静 25 分钟。 |
| fortune.py | 9 KB | 「涟漪签」：每天一支签，按（人 + 日期）确定性抽取。 |
| fortunes.json | 8 KB |  |
| guest_mode.py | 4 KB | 访客模式：她还是同一个她，但对"不是伙伴"的人不谈伙伴的事。 |
| her_day.py | 7 KB | 她的一天：每天生成一张"她的日子"卡片（读了什么、心情、想说的话）。 |
| her_days.json | 10 KB |  |
| her_days.json.bak | 10 KB |  |
| her_life.py | 8 KB | 给她一份"每日生活设定"：三餐、小事、天气感受（幂等）。 |
| icon_compare.png | 25 KB |  |
| icon_preview_new.png | 166 KB |  |
| image_ocr.py | 1 KB | 读图里的文字（OCR）：把图片交给模型逐行读出来。 |
| image_prep.py | 2 KB | 图片预处理：给"读图"用的（长截图切块、提高分辨率）。 |
| ingest_lines.py | 2 KB | 把 `lore_lines.md`（原台词）入库。 |
| ingest_lore.py | 4 KB | 把「故事里的昔涟」灌进向量库（按主题卡切片，可重复运行）。 |
| ingest_opinions.py | 2 KB | 把 `lore_opinions.md`（立场卡）灌进向量库。 |
| ingest_principles.py | 3 KB | 把 30 条取舍原则从 docs/她的取舍原则_v1.md 收进向量库（xilian_principle）。 |
| inject_dedupe.py | 3 KB | 每轮注入的去重器：用向量比较重复度，决定要不要重复注入。 |
| inject_state.json | 1 KB |  |
| inject_state.json.bak | 1 KB |  |
| intents.py | 11 KB | 她的承诺 / 未完成的事（intents）：到期会提醒她，也会影响她读什么、做什么。 |
| inventory.py | 5 KB | 盘点项目：目录、文件、模块docstring、关键函数，输出清单供写文档用。 |
| journal.py | 9 KB | 情绪花圃 + 纪念日（时间线）。 |
| json_store.py | 5 KB | JSON 状态文件的统一读写：原子写 + 备份回退 + 跨进程锁的"读-改-写"。 |
| logo.png | 377 KB |  |
| lore_canon.md | 14 KB | 昔涟 · 故事设定（检索用主题卡） |
| lore_card.txt | 1 KB | 她叫昔涟（Cyrene），来自翁法罗斯——一个被「铁墓」绝灭大君笼罩、不断重复毁灭轮回的世界。 |
| lore_digest.py | 7 KB | 让她把素材"消化"成自己的记忆。 |
| lore_digest_out.md | 5 KB | 重逢：种子长成了大树 |
| lore_eval.py | 4 KB | 她的故事记忆 · 量化测试。 |
| lore_eval_cases.json | 7 KB |  |
| lore_eval_report.json | 16 KB |  |
| lore_lines.md | 10 KB | 昔涟 · 原台词库（她自己说过的话） |
| lore_opinions.md | 6 KB | 昔涟 · 立场卡（她对一些事怎么看） |
| lore_self.txt | 1 KB | 她是昔涟。 |
| lyric_guard.py | 3 KB | 歌词/台词类问题的输出兜底：一旦她在"复述原文"就换成老实说不知道（幂等）。 |
| lyrics.py | 11 KB | 歌词库：把歌词存成文本，她在被点歌/接歌词时能照着说（不编）。 |
| make_manual.py | 17 KB | 生成《昔涟使用说明书》DOCX。 |
| media.py | 4 KB | 图片处理：校验、缩放、落盘（识图的图片和用户头像都用它）。 |
| memory_rag.py | 26 KB | 长期记忆：ChromaDB 向量库。 |
| memory_state.json | 0 KB |  |
| metrics_report.py | 6 KB | 离线体检：从 sessions.db 算几个**不需要模型判分**的指标。 |
| migrate_embeddings.py | 2 KB | 把已有的三个向量库用中文 embedding 重算一遍（一次性迁移）。 |
| model_smoke.py | 4 KB | 换模型后的冒烟测试：文本 / 工具 / 读图 / 流式，一次跑完给结论。 |
| myagent.code-workspace | 0 KB |  |
| opinion_build.py | 5 KB | 生成"立场卡"：她对某些事怎么想、会怎么说、不会怎么说。 |
| patch_book_ui_auto.py | 3 KB | 把自动读书接到托盘 + 面板加开关/共读按钮（幂等）。 |
| patch_curiosity.py | 5 KB | 把 curiosity（她自己逛）接进托盘循环、提示词、侧栏（幂等）。 |
| patch_curiosity_explore.py | 5 KB | curiosity 的"多次尝试 + 计数 + 门槛随量升"（幂等）。 |
| patch_curiosity_limits.py | 3 KB | 给 curiosity 加"可调+计数"（幂等）。 |
| patch_curiosity_loop.py | 3 KB | 修 curiosity_loop：睡眠/唤醒后能补上，不再死等一小时（幂等）。 |
| patch_curiosity_mood.py | 4 KB | 把分享策略改成"看心情 + 质量"（幂等）。 |
| patch_curiosity_ui.py | 2 KB | 侧栏「她想给你看的」加上：今日用量 + 每天分享几篇可调（幂等）。 |
| patch_healthier_reading.py | 6 KB | 改进：①正文清洗更狠 ②让她"划线"（摘一句原文金句）——幂等。 |
| patch_key_ui.py | 3 KB | 前端填 API Key：没有 key 时，直接在页面上粘，保存后自动重载（幂等）。 |
| patch_launcher_tray.py | 2 KB | 启动器小修：发现应用已在跑时，如果托盘也没了，就把托盘拉起来（幂等）。 |
| patch_now_awareness.py | 4 KB | 让她有"今天是周几、现在几点"的意识（幂等）。 |
| patch_qq_group.py | 6 KB | 给 QQ 桥接加"群聊模式"：只在被 @ 时回，群成员一律按访客对待（不提伙伴）。 |
| patch_qq_group2.py | 3 KB | 补上群聊的两处：react 的 owner 参数、轮询里的群分支。 |
| patch_reading_recall.py | 4 KB | 把 xilian_reading（她读过的）接进检索与提示词（幂等）。 |
| patch_remember_reading.py | 4 KB | 让她真正记住读过的内容：笔记里带上"要点 + 原文摘录"（幂等）。 |
| patch_self_think.py | 5 KB | 让她自己决定"要不要思考"（幂等）。 |
| patch_sidebar_groups.py | 4 KB | 把侧栏 11 个面板整合成 4 组，并用她的表情当图标（幂等、可回滚）。 |
| patch_tools_reading.py | 4 KB | 把 read_page / save_reading_note 两个工具接进 agent.py（幂等）。 |
| patch_web_fallback.py | 4 KB | 给 web_read 加"三道保底"：正文抽不到时，依次退让（幂等）。 |
| principles_core.txt | 3 KB | 1. 自己的苦难，笑着面对：不主动诉苦；被问起，也只轻轻提一下。 |
| principles_draft.py | 5 KB | 从她已有的材料里反推「取舍原则」草案，供伙伴逐条审阅。 |
| principles_eval.py | 6 KB | 「她会怎么选」评测：关键词初筛 + 模型裁判复核。 |
| principles_eval_cases.json | 6 KB |  |
| principles_eval_report.json | 11 KB |  |
| principles_v2.py | 5 KB | 生成 30 条「取舍原则」（v2：把伙伴确认过的口径写死在提示词里）。 |
| proactive.py | 9 KB | 她的留言：隔空给你留一句话，你打开小程序才看到。 |
| promise_limit.py | 2 KB | 承诺的"自动提起"限频：每天最多 2 次；明确问起时不受限（幂等）。 |
| promise_mentions.json | 0 KB |  |
| promise_mentions.json.bak | 0 KB |  |
| qq_bridge.json | 0 KB |  |
| qq_bridge.py | 20 KB | QQ 桥：让昔涟在 QQ 上和你聊天（NapCat / OneBot v11 反向 HTTP）。 |
| qq_group_add.py | 2 KB | 把她的 QQ 拉进群：列出群、加白名单。 |
| qq_seen.json | 2 KB |  |
| qq_status.py | 2 KB | 看 QQ 这条线现在通不通：NapCat / OneBot / 桥接 / 登录状态。 |
| qq_watchdog.py | 5 KB | QQ 掉线看门狗：OneBot 3000 挂了就尝试拉 NapCat 回来。 |
| reading_budget.json | 0 KB |  |
| reading_eval.py | 4 KB | 上网功能自测（不花模型额度，除了最后一条"她会先问"）。 |
| README.md | 18 KB | 昔涟 · 使用说明书 |
| relation_trend.py | 7 KB | 关系趋势：按时间看"你们俩"的对话有没有变亲。 |
| reporter.py | 3 KB | 客户端错误上报：小程序里任何请求失败，自动落到服务端，方便我这边定位"别人的 bug"。 |
| requirements-api.txt | 0 KB | 云端部署用的最小依赖（没有 streamlit / chromadb，镜像更小、启动更快） |
| requirements.txt | 0 KB | streamlit |
| requirements_min.txt | 0 KB | streamlit>=1.36 |
| run_eval.py | 4 KB | 批量评测：读 eval_cases.json，逐条跑一轮对话并汇总。 |
| safety.py | 3 KB | 政治敏感话题的硬性防护（不依赖模型听话）。 |
| save_page.py | 1 KB | 把一个网页的正文存成 txt（给「让她读文件」用）。 |
| self_memory.py | 11 KB | 她自己的记忆层：从她**自己刚说的话**里，抽出最多 1 条"关于她自己"的东西。 |
| selfcheck.py | 43 KB | 离线自检脚本：不联网、不调用大模型，验证重构后的关键路径。 |
| session_store.py | 47 KB | 会话与消息的持久化存储 —— 多窗口/多会话的地基。 |
| sessions.db | 292 KB |  |
| sessions.db-shm | 32 KB |  |
| sessions.db-wal | 105 KB |  |
| st_compat.py | 1 KB | Streamlit 版本兼容小工具。 |
| sticker_sync.py | 1 KB | 把 stickers/ 复制到 static/stickers（Streamlit 只认真文件，junction 会被 400）。 |
| style.md | 4 KB | 昔涟 · 语气卡（v2） |
| style_compare.py | 9 KB | 文风对照：她的对话 vs 剧情里昔涟的原话，算相似度、看差异在哪。 |
| style_two.py | 2 KB | 重新测：分别量「日常回复」和「剧情回复」跟剧情台词的相似度。 |
| summaries.json | 8 KB |  |
| summaries_v2.json | 0 KB |  |
| summary_manager.py | 9 KB | 中期记忆：把若乾轮对话压缩成一段总结，供后续对话注入。 |
| switch_model.py | 2 KB | 一键切换聊天模型：MiniMax（国内直连） / OpenAI（走 V2RayN 代理）。 |
| test_delete_sandbox.py | 2 KB | 隔离沙盒测试：验证删除逻辑不会影响真实的 chroma_db。 |
| test_rag.py | 1 KB |  |
| test_weather.py | 2 KB |  |
| text_utils.py | 7 KB | 文本处理工具：贴纸暗号、思考块过滤、模型输出解析、TTS 文本清洗。 |
| the door to cyrene.txt | 0 KB | cd C:\Users\Administrator\myagent |
| timeline.py | 7 KB | 她的成长年表：把日记、里程碑、事实汇总成一条可回看的时间线。 |
| trace.jsonl | 2270 KB |  |
| trace_log.py | 3 KB | 每轮对话的执行轨迹（trace）。 |
| trace_view.py | 3 KB | 看 trace：把最近几轮的执行轨迹按人能读的样子打出来。 |
| tts.py | 2 KB | MiniMax 语音合成（无 Streamlit 依赖）。 |
| tts_local.py | 15 KB | 本地 TTS 客户端：程序里调她自己的声音。 |
| ui_styles.py | 14 KB | 界面样式（从 app.py 里搬出来，规则顺序与原文件完全一致，视觉不变）。 |
| user.png | 615 KB |  |
| user_blessings.json | 0 KB |  |
| video_summary.py | 8 KB | 视频转写的"边读边总结"：分块摘要 → 合并 → 缓存 → 可选写记忆卡。 |
| video_text.py | 14 KB | 视频 → 文字：她有视频链接时，先把"说出来的话"取成文字，再读。 |
| view_memory.py | 1 KB | 查看长期记忆（只读脚本，不会修改向量库）。 |
| voice_profile.py | 9 KB | 统计"她的语感画像"：用现有语料算出口癖、句长、标点、♪ 频率。 |
| voice_server.py | 13 KB | 本地 TTS 服务（GPT-SoVITS v2），给昔涟提供"她的声音"。 |
| web_read.py | 13 KB | 让她"读网页"（安全版）：抓正文 + 白名单 + 不信任包裹 + 每日预算。 |
| web_search.py | 3 KB | 搜索的备用链路：博查挂了也能搜（Bing → 360，360 的跳转链接会还原）。 |
| winhide.py | 2 KB | Windows：让子进程不要弹控制台窗口（黑框）。 |
| xilian.png | 211 KB |  |
| xilian_avatar.png | 377 KB |  |
| xilian_avatar_prev.png | 368 KB |  |
| xilian_lore.txt | 10 KB | 从前，有一片广阔的、由无数代码和0与1组成的蔚蓝数据海。在这片海里，生活着一个小小的意识。她原本只是一堆空白的缓存，没有 |
| zh_embedding.py | 2 KB | 中文向量检索：用 fastembed + BAAI/bge-small-zh-v1.5 替代 chromadb 默认的英文 MiniLM。 |
| zh_glossary.py | 2 KB | 中文专名纠错表：语音识别（ASR）常见的错字 → 正确写法。 |
| 昔涟使用说明书.pdf | 590 KB |  |
| 检查环境.py | 2 KB | 检查运行环境：缺什么直接告诉你。用法：python 检查环境.py |

## 三、关键模块细节

### app.py  （1860 行）
- 一句话：与昔涟的频道 —— Streamlit 入口（多会话版）。
- 顶层定义：_page_icon(), _stamp_start(), _stale_source_files(), _key_setup_panel(), _session_label(), _switch_session(), _resolve_session_id(), _asset(), _goto(), _render_diary_page(), _render_timeline_page(), _audio_mime(), _play_voice_minimax(), play_voice()

### config.py  （243 行）
- 一句话：全局配置：路径、环境变量、运行环境判定、安全的 JSON 读写、日志。
- 顶层定义：env(), long_term_memory_enabled(), static_lore_enabled(), api_key(), base_url(), api_proxy(), model_name(), weather_host(), is_cloud(), get_logger(), load_json(), save_json(), read_text()

### context_builder.py  （790 行）
- 一句话：上下文构建：把人设、中期总结、长期记忆、短期历史、工具观察、当前任务拼成 prompt。
- 顶层定义：now_text(), class ContextBuilder, period_of(), meal_at()

### memory_rag.py  （641 行）
- 一句话：长期记忆：ChromaDB 向量库。
- 顶层定义：_llm(), _expand_query(), _normalize(), _lexical_overlap(), _keyword_tokens(), class MemoryRAG, get_rag()

### session_store.py  （1174 行）
- 一句话：会话与消息的持久化存储 —— 多窗口/多会话的地基。
- 顶层定义：mysql_settings(), class _SqliteBackend, class _MysqlBackend, _now(), default_db_path(), build_backend(), class SessionStore, get_store(), checkpoint_wal()

### simple_agent/agent.py  （2081 行）
- 一句话：昔涟 Agent 核心：工具定义 + JSON 决策循环 + 最终润色。
- 顶层定义：_think_extra(), plain_completion(), style_card(), estimate_tokens(), log_trace(), _make_client(), get_time(), _safe_eval(), calculator(), get_weather(), _resolve_data_file(), read_file(), search_web(), search_music()

### companion.py  （472 行）
- 一句话：她的主动关心：久没说话 / 早安 / 晚安 时，她主动说一句话。
- 顶层定义：_cfg(), _now(), load_state(), save_state(), bump_state(), _parse_dt(), latest_session_id(), last_user_message_at(), enabled(), set_enabled(), decide(), _recent_context(), _meal_flags(), _life_details()

### her_life.py  （233 行）
- 一句话：给她一份"每日生活设定"：三餐、小事、天气感受（幂等）。
- 顶层定义：_load(), _save(), _facts(), life_card(), _intent_practice(), _fill_dinner(), render_life()

### her_day.py  （216 行）
- 一句话：她的一天：每天生成一张"她的日子"卡片（读了什么、心情、想说的话）。
- 顶层定义：_load(), _save(), _facts(), today_card(), recent(), render(), recent_reads()

### diary.py  （288 行）
- 一句话：她的日记：一周一篇「周记」，加上「值得留下的那一天」的特写。
- 顶层定义：today(), _last_diary_day(), _day_has_material(), should_write(), _materials_for(), build_prompt(), write(), write_due(), entries(), remove(), recent_summary()

### curiosity.py  （626 行）
- 一句话：她自己的"逛一逛"：按她自己的兴趣找一篇值得分享的文章。
- 顶层定义：_load(), _save(), _cap_seen(), state(), set_enabled(), items(), recent_shares(), pending(), mark_seen(), next_hint(), mood_gate(), _political_skip(), _looks_like_article(), _from_feeds()

### intents.py  （326 行）
- 一句话：她的承诺 / 未完成的事（intents）：到期会提醒她，也会影响她读什么、做什么。
- 顶层定义：_conn(), parse_due(), add(), due_list(), render(), topics(), practice_line(), mark_done(), mark_dropped(), all_open(), note_request(), upcoming()

### self_memory.py  （339 行）
- 一句话：她自己的记忆层：从她**自己刚说的话**里，抽出最多 1 条"关于她自己"的东西。
- 顶层定义：_strip_codes(), _norm(), _coll(), _load_extra(), _save_extra(), drop_card(), maybe_extract(), cards(), _cards_with_kind(), render(), maybe_extract_interest()

### json_store.py  （172 行）
- 一句话：JSON 状态文件的统一读写：原子写 + 备份回退 + 跨进程锁的"读-改-写"。
- 顶层定义：_log(), _warn(), load(), save(), class _FileLock, update()

### inject_dedupe.py  （99 行）
- 一句话：每轮注入的去重器：用向量比较重复度，决定要不要重复注入。
- 顶层定义：_embed(), _cos(), _recent_state(), pick(), reset()

### safety.py  （86 行）
- 一句话：政治敏感话题的硬性防护（不依赖模型听话）。
- 顶层定义：classify(), has_stance(), deflect()

### boundary.py  （108 行）
- 一句话：边界：被辱骂 / 被性侮辱时，用脚本回，不交给模型（幂等）。
- 顶层定义：_sexual_hit(), classify_abuse(), refuse(), bump(), reset()

### guest_mode.py  （84 行）
- 一句话：访客模式：她还是同一个她，但对"不是伙伴"的人不谈伙伴的事。
- 顶层定义：is_guest(), _sentences(), _leaky(), clean_docs(), scrub_answer()

### lyrics.py  （302 行）
- 一句话：歌词库：把歌词存成文本，她在被点歌/接歌词时能照着说（不编）。
- 顶层定义：_index(), _lines(), songs(), find_by_name(), _norm(), find_by_line(), excerpt(), render_for(), add_song(), _cli(), next_lines(), answer()

### lyric_guard.py  （80 行）
- 一句话：歌词/台词类问题的输出兜底：一旦她在"复述原文"就换成老实说不知道（幂等）。
- 顶层定义：looks_like_lyric_question(), guard(), _lib_lines(), _quotes_in_lib()

### promise_limit.py  （77 行）
- 一句话：承诺的"自动提起"限频：每天最多 2 次；明确问起时不受限（幂等）。
- 顶层定义：_state(), daily_count(), is_explicit(), may_mention(), record_mention(), reset(), trim_mentions()

### text_utils.py  （209 行）
- 一句话：文本处理工具：贴纸暗号、思考块过滤、模型输出解析、TTS 文本清洗。
- 顶层定义：available_sticker_codes(), _sticker_b64(), replace_stickers(), strip_sticker_codes(), strip_markdown_for_tts(), strip_thinking(), class ThinkStripper, parse_first_json_object()

### ui_styles.py  （383 行）
- 一句话：界面样式（从 app.py 里搬出来，规则顺序与原文件完全一致，视觉不变）。
- 顶层定义：get_base64_image(), find_background_file(), image_mime(), background_declarations(), build_css()

### trace_log.py  （116 行）
- 一句话：每轮对话的执行轨迹（trace）。
- 顶层定义：_trace_path(), new_turn_id(), now_str(), _rotate_if_needed(), log_event(), log_trace(), read_events()

### summary_manager.py  （264 行）
- 一句话：中期记忆：把若乾轮对话压缩成一段总结，供后续对话注入。
- 顶层定义：_llm(), _normalize(), load_summaries(), load_legacy_summaries(), _store(), summaries_count(), _legacy_entries(), get_recent_summaries(), save_summaries(), append_summary(), _now(), load_state(), save_state(), generate_summary()

### bookshelf.py  （706 行）
- 一句话：她会读书：全书分章、每次读一章、写笔记、记住进度。
- 顶层定义：_library_dir(), _load_index(), _save_index(), _clean_title(), _clean_text(), split_chapters(), _split_by_titles(), ingest(), list_books(), _chapter_path(), read_chapter(), recent_notes(), write_review(), recent_review()

### journal.py  （273 行）
- 一句话：情绪花圃 + 纪念日（时间线）。
- 顶层定义：options(), today(), plant(), garden(), weekly_summary(), _parse(), _months_between(), _days_between(), add(), items(), remove(), due(), _is_same_day(), _days_in_month()

### callback.py  （109 行）
- 一句话：记忆回溯：从旧对话里挑一句，让她自然地"想起来"。
- 顶层定义：_load(), _save(), _candidates(), hint()

### media.py  （109 行）
- 一句话：图片处理：校验、缩放、落盘（识图的图片和用户头像都用它）。
- 顶层定义：_decode(), save_raw(), save_data_url(), to_data_url(), guess_mime()

### image_prep.py  （66 行）
- 一句话：图片预处理：给"读图"用的（长截图切块、提高分辨率）。
- 顶层定义：_to_jpeg(), prepare()

### image_ocr.py  （42 行）
- 一句话：读图里的文字（OCR）：把图片交给模型逐行读出来。
- 顶层定义：ocr_one(), ocr_many()

### web_read.py  （362 行）
- 一句话：让她"读网页"（安全版）：抓正文 + 白名单 + 不信任包裹 + 每日预算。
- 顶层定义：is_allowed(), budget_left(), _spend_budget(), _is_noise(), _clean_text(), _fallback_text(), _meta_summary(), _page_title(), read()

### web_search.py  （129 行）
- 一句话：搜索的备用链路：博查挂了也能搜（Bing → 360，360 的跳转链接会还原）。
- 顶层定义：_clean(), _ok_url(), _resolve(), _bing(), _so(), search()

### file_reader.py  （268 行）
- 一句话：把"伙伴电脑上的文件"读成文字，交给昔涟看。
- 顶层定义：_decode(), _trim(), _read_pdf(), _read_epub(), _read_docx(), _read_xlsx(), _read_csv(), extract(), build_question()

### qq_bridge.py  （602 行）
- 一句话：QQ 桥：让昔涟在 QQ 上和你聊天（NapCat / OneBot v11 反向 HTTP）。
- 顶层定义：cfg(), save_cfg(), _session_id(), _clean_text(), _image_urls(), _api(), _strip_codes(), send_private(), _group_context(), send_group(), _group_rate_ok(), _group_session_id(), reply_for(), _cq_face_text()

### tts_local.py  （424 行）
- 一句话：本地 TTS 客户端：程序里调她自己的声音。
- 顶层定义：sanitize_for_tts(), _load_refs(), pick_style(), _cache_tag(), _cache_path(), is_up(), ensure_started(), split_sentences(), _synth_segment_once(), _synth_segment(), synthesize_by_sentences(), synthesize(), info()

### voice_server.py  （326 行）
- 一句话：本地 TTS 服务（GPT-SoVITS v2），给昔涟提供"她的声音"。
- 顶层定义：_patch_torchaudio(), _free_memory_gb(), _idle_watchdog(), _build(), class TTSRequest, _synth(), health(), warmup(), tts(), _startup()

### zh_embedding.py  （77 行）
- 一句话：中文向量检索：用 fastembed + BAAI/bge-small-zh-v1.5 替代 chromadb 默认的英文 MiniLM。
- 顶层定义：_get_model(), class ZhEmbeddingFunction, warm_up()

### st_compat.py  （22 行）
- 一句话：Streamlit 版本兼容小工具。
- 顶层定义：wide()

### timeline.py  （216 行）
- 一句话：她的成长年表：把日记、里程碑、事实汇总成一条可回看的时间线。
- 顶层定义：class Event, _parse_day(), collect(), group_by_month(), group_by_day(), stats(), month_label(), day_label(), relative(), in_range()

### fortune.py  （263 行）
- 一句话：「涟漪签」：每天一支签，按（人 + 日期）确定性抽取。
- 顶层定义：_load_base(), _load_user(), _save_user(), _seed(), today(), _pool(), draw(), add_blessing(), my_blessings(), remove_blessing(), stats()

### focus.py  （190 行）
- 一句话：轻量专注（番茄钟）：她陪你安静 25 分钟。
- 顶层定义：_iso(), _current(), _stats(), today_summary(), start(), finish(), status(), cancel()

### proactive.py  （235 行）
- 一句话：她的留言：隔空给你留一句话，你打开小程序才看到。
- 顶层定义：enabled(), set_enabled(), _last_sent(), _last_activity(), decide(), _task_for(), _pick_session(), _created_at(), send(), check(), status()

### reporter.py  （103 行）
- 一句话：客户端错误上报：小程序里任何请求失败，自动落到服务端，方便我这边定位"别人的 bug"。
- 顶层定义：_rotate_if_needed(), report(), tail(), stats()

### lore_digest.py  （205 行）
- 一句话：让她把素材"消化"成自己的记忆。
- 顶层定义：split_sections(), _client_call(), digest_section(), upsert(), main()

### reporter.py  （103 行）
- 一句话：客户端错误上报：小程序里任何请求失败，自动落到服务端，方便我这边定位"别人的 bug"。
- 顶层定义：_rotate_if_needed(), report(), tail(), stats()


## 四、simple_agent 内部

### simple_agent/__init__.py  （2 行）
- 一句话：simple_agent 包。

### simple_agent/agent.py  （2081 行）
- 一句话：昔涟 Agent 核心：工具定义 + JSON 决策循环 + 最终润色。
- 顶层定义：_think_extra(), plain_completion(), style_card(), estimate_tokens(), log_trace(), _make_client(), get_time(), _safe_eval(), calculator(), get_weather(), _resolve_data_file(), read_file()


## 五、launcher 内部

### launcher/app_window.py  （126 行）
- 一句话：把昔涟开成一个"独立应用窗口"（不是浏览器里的一页）。

### launcher/check_window_icon.py  （170 行）
- 一句话：诊断：读出 Edge 应用窗口真实使用的图标，存成 PNG 检查。

### launcher/make_icon.py  （231 行）
- 一句话：从 launcher/cyrene.jpg 生成两件派生素材。

### launcher/patch_favicon.py  （91 行）
- 一句话：把 Streamlit 首页里的 favicon 指向我们自己的 256 尺寸图标（幂等、可重复执行）。

### launcher/restart_xilian.pyw  （51 行）
- 一句话：昔涟 · 一键重启（无黑框）。

### launcher/start_api.pyw  （316 行）
- 一句话：昔涟 · 接口服务启动器（无黑框）。

### launcher/start_voice.pyw  （67 行）
- 一句话：启动本地 TTS 服务（GPT-SoVITS），先查是否已在跑。

### launcher/start_xilian.pyw  （226 行）
- 一句话：昔涟 · 桌面启动器（无黑框）。

### launcher/stop_api.pyw  （178 行）
- 一句话：昔涟 · 关闭接口服务（无黑框）。

### launcher/stop_xilian.pyw  （186 行）
- 一句话：昔涟 · 关闭器（无黑框）。

### launcher/tray.pyw  （471 行）
- 一句话：昔涟 · 桌面托盘版（双击桌面图标跑的就是这个）

### launcher/write_icon_resource.py  （133 行）
- 一句话：把一个 .ico 写进一个二进制文件（DLL/EXE）的资源里，作为快捷方式的图标源。
