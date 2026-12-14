# 审计报告（codeaf · 第一阶段只读审计）

范围：全仓源码（*.py、*.md、tools/、tests/、docs/），不含 `.env`、`sessions.db`、`chroma_db/`、`dist/`、`.venv-ragas/`、`_backups/` 等运行/构建产物与第三方依赖。
结论日期：2026-12-13。本阶段**未修改任何文件**，仅新建本报告。

---

## A. 隐私审计

扫描对象：硬编码的 Windows 绝对路径、QQ 号/群号、真实姓名/昵称、主机名、密钥形状（`sk-…`、`SESSDATA=`、`*_API_KEY=`）。

总判定：**没有发现明文密钥或真实 QQ 号写入代码**。`.env.example`、`qq_bridge.example.json` 都是占位符，`config.py` 里所有 key 都走 `env()` 从环境读取。真正的"泄漏"集中在**硬编码的本机绝对路径**（含主机名 `Administrator`、私有盘符 `D:\XilianVoice`、`D:\XilianQQ`），以及两个工具脚本里把 GitHub 用户名 `chenyu` 当"命中词"硬编码。下面逐条列出。

### A1. 硬编码 Windows 绝对路径（含主机名 `Administrator` 与私有目录）

| # | 文件:行 | 命中文本 | 为什么算泄漏 | 建议改法 |
|---|---------|----------|--------------|----------|
| 1 | `_analysis/app_blocks.py:6` | `SRC = open(r"C:\Users\Administrator\myagent\app.py")` | 泄漏主机用户名 `Administrator` 与私人目录结构 `myagent`，且路径与具体机器绑定，换机即失效 | `_analysis/` 已在 `.gitignore`、不入库；即便入库也应改为 `Path(__file__).resolve().parent.parent / "app.py"` |
| 2 | `_analysis/classify.py:5` | `ROOT = r"C:\Users\Administrator\myagent"` | 同上 | 同上，改 `Path(__file__).parent.parent` |
| 3 | `_analysis/cost.py:7` | `r"C:\Users\Administrator\myagent\trace.jsonl"` | 同上 | 同上 |
| 4 | `_analysis/encoding.py:4` | `ROOT = r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 5 | `_analysis/fix_order.py:12` | `r"C:\Users\Administrator\myagent\app.py"` | 同上 | 同上 |
| 6 | `_analysis/fix_shims.py:12` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 7 | `_analysis/graph.py:8` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 8 | `_analysis/lib_graph.py:6` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 9 | `_analysis/move.py:13` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 10 | `_analysis/precheck.py:4` | `sys.path.insert(0, r"C:\Users\Administrator\myagent\_analysis")` | 同上 | 同上 |
| 11 | `_analysis/split_app.py:13` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 12 | `_analysis/split_tools.py:15` | `r"C:\Users\Administrator\myagent"` | 同上 | 同上 |
| 13 | `_analysis/cyrene_asar/asar_extract.py:12-13` | `C:\Users\Administrator\AppData\Local\Programs\Cyrene\resources\app.asar` + `...myagent\_analysis\...` | 主机用户名 + 私有工具安装路径 | 同上，改为相对/环境变量 |
| 14 | `_analysis/cyrene_asar/asar_list.py:17-18` | 同 #13 | 同上 | 同上 |
| 15 | `_analysis/xilian_audit/build_phases.py:12-14` | `r"C:\Users\Administrator\.dsh\sessions\--C-Users-Administrator-myagent--"` + OUT 路径 | **最敏感**：泄漏主机用户名 + 另一个 AI 工具的会话目录命名 `.dsh/sessions/--C-Users-Administrator-myagent--`，以及一个 session UUID `9e56a492-…`（本机唯一标识） | 该文件整体是"从 DSH 会话抽帧"的一次性脚本，建议改为环境变量传入路径 + 删除硬编码 UUID |
| 16 | `_analysis/xilian_audit/extract_sessions.py:13-14` | 同 #15 | 同上 | 同上 |
| 17 | `config.py:103` | `# local：本地 GPT-SoVITS（她自己的声音，需 D:\XilianVoice 那套环境）` | 注释里出现私有盘符路径。`D:\XilianVoice` 是作者机器的专属目录名，暴露"这个人装了本地语音环境、放在哪个盘" | 注释改为占位符，如 `需本地 GPT-SoVITS 环境（见 docs）` |
| 18 | `video_text.py:28` | `TTS_PY = Path(r"D:\XilianVoice\venv\Scripts\python.exe")` | **代码里硬编码私有绝对路径**，且主应用运行会实际引用；换机必崩，也暴露目录结构 | 改为 `config.env("XILIAN_TTS_PY")` 或相对 `config.BASE_DIR` 推导 |
| 19 | `voice_server.py:30` | `GSV_ROOT = Path(r"D:\XilianVoice\GPT-SoVITS")` | 同上 | 同上 |
| 20 | `voice_tools/check_env.py:41` | `ROOT = Path(r"D:\XilianVoice\GPT-SoVITS")` | 调试工具硬编码路径 | 同上 |
| 21 | `voice_tools/fetch_models.py:14` | `TARGET = Path(r"D:\XilianVoice\GPT-SoVITS\pretrained_models")` | 同上 | 同上 |
| 22 | `voice_tools/fetch_rvc_assets.py:14` | `RVC = Path(r"D:\XilianSVC\RVC")` | 暴露另一私有目录 `D:\XilianSVC\RVC` | 同上 |
| 23 | `tools/qq_status.py:30` | `WEBUI_CFG = Path(r"D:\XilianQQ\NapCat\config\webui.json")` | 暴露 `D:\XilianQQ\NapCat`（QQ 机器人框架安装路径） | 改为环境变量 / 相对路径 |
| 24 | `tools/qq_up.py:29` | `NAPCAT_DIR = Path(r"D:\XilianQQ\NapCat")` | 同上 | 同上 |
| 25 | `tools/qq_watchdog.py:46` | `NAPcat_DIR = Path(r"D:\XilianQQ\NapCat")` | 同上 | 同上 |

> 注：A1 中的 `_analysis/`、`voice_tools/`、`tools/qq_*.py` 大部分是**开发/一次性/调试脚本**，其中 `_analysis/` 已被 `.gitignore` 排除、不入版本库。真正需要优先修的运行态路径是 `video_text.py:28`、`voice_server.py:30`、`config.py:103`（主应用会走到），其次是 `tools/qq_*.py`（QQ 桥接运维脚本）。

### A2. 真实姓名 / 昵称 / 主机名 / QQ 号

| # | 文件:行 | 命中文本 | 为什么算泄漏 | 建议改法 |
|---|---------|----------|--------------|----------|
| 26 | `tools/audit_package_json.py:20`、`tools/audit_repo_private.py:17` | `"chenyu", "伙伴他", "他说", "她妈", "家里", "电话", "请假", "宿舍", "考试"` | `chenyu` 是 GitHub 用户名（作者公开身份），其余是审计脚本的隐私词表 | `chenyu` 属公开信息、可接受；词表本身是功能所需，无需改 |
| 27 | `tools/make_release.py:93` | `_MARKERS = ("chenyu", "flask-b1dn")` | `flask-b1dn` 是私有 QQ 会话 id 片段，硬编码进发布脚本作为过滤标记 | 无泄漏风险（本身是**过滤词**），但把私有 id 片段留在发货脚本里语义上不妥，建议注释说明来源 |
| 28 | `tools/scan_package.py:24,36` | `HARD = [b"myagent", b"flask-b1dn"]`；`SOFT = {b"chenyu": …, b"Administrator": …}` | 与 #27 相同：`flask-b1dn`、`myagent` 是私有目录/会话片段；`Administrator` 是 Windows 默认用户名，官方 Python 二进制里自带，不算个人隐私 | `scan_package.py` 本就是**检测**脚本，命中词是它的功能；无泄漏。可保留 |
| 29 | `config.py`（全局，贯穿） | `env("XILIAN_TTS_*")`、`env("OPENAI_*")` 等 | 全部走环境变量，**无硬编码密钥** | 无需改 |

未发现：真实 QQ 号、群号、真实姓名、手机号、家庭住址写入任何源码/文档。`qq_bridge.example.json` 里是 `"\u003c你的QQ号\u003e"` / `"\u003c群号\u003e"` 占位符，安全。

### A3. 密钥形状（sk-… / SESSDATA / API_KEY）

| # | 文件 | 判定 |
|---|------|------|
| 30 | 全部源码（除 `dist/`、`.venv-ragas/`、`_backups/` 外） | **未发现真实 `sk-…`、`SESSDATA=`、`*_API_KEY=` 明文值**。`bili_fetch.py:62`、`music_url.py:30`、`simple_agent/tools.py` 里的 `SESSDATA` 都从 `config.env("BILI_SESSDATA")` 读，不落码。 |

> 结论：源码层**无密钥泄漏**。唯一风险点是 `.env` 与 `.env.bak-1105-1516`（前者已 gitignore，后者已由 `*.bak-*` / `.env.bak*` 规则覆盖），两者都未入版本库。建议确认 `.env.bak-1105-1516` 是否需要保留或删除，但**本阶段不动**。

---

## B. 打包脚本的失败路径

读完了 `tools/make_release.py`、`tools/make_offline.py`、`tools/clean_offline.py`、`tools/scan_package.py`。下面按 brief 的问题逐项回答。

### B1. 出错时会留下半成品 zip 吗？——**会**

| 脚本 | 半成品风险点 | 说明 |
|------|--------------|------|
| `make_release.py` | `make_zip()` 里先 `zpath.unlink()` 再用 `zipfile.ZipFile(zpath, "w")` 逐文件写；**若中途出错（磁盘满、文件被锁），zip 停留在半写状态**，且 `.sha256` 只在最后写。 | 半成品 zip + 缺失的 sha256 会同时留在 `dist/` |
| `make_offline.py` | 同 `make_release.py`，且它**不调用** `clean_offline.py`，其 `make_zip()` 独立重写了一份（两处 zip 逻辑重复）。中途失败一样留半成品。 | 另有 `build_cache/` 里下载到一半的 tar，但那个有 `st_size > 1_000_000` 的缓存判断，风险较低 |
| `clean_offline.py` | `clean()` 直接对 `dist/xilian_offline/` 删除 pyc/pdb/log，**不可逆地破坏 OFFLINE 目录后**再 `make_zip()`；若 zip 中途失败，目录已被清理却拿不到成品 zip。 | 清理与压缩耦合，无回滚 |

**共同缺陷**：三个脚本都是"先删旧、再写新"，且 `ZipFile` 直写最终文件名，**没有写临时文件后再原子 rename 的机制**，也没有 `try/finally` 清理。

### B2. 有没有 sha256 校验？——**有生成、无校验**

- 三个脚本都**生成** `.sha256`（格式 `digest  filename`，与 `sha256sum` 一致）。
- 但**没有任何一处读回 `.sha256` 去校验 zip 完整性**。`tools/verify_install.py` 校的是依赖/env，不校 zip 本身；`tools/scan_package.py` 只扫字符串，不算校验。
- `make_release.py` 用 `hashlib.sha256(zpath.read_bytes())`（整文件读进内存，大包会撑内存）；`make_offline.py` 和 `clean_offline.py` 用分块流式——三处实现不一致。

### B3. 有没有 --dry-run？——**没有**

- `make_release.py` 只有 `--dir-only`（只铺目录不压缩），无 `--dry-run`。
- `make_offline.py` 只有 `--no-zip`、`--reuse`，无 `--dry-run`。
- `clean_offline.py` 无任何参数，直接 `clean()` + 重新压缩，**无预览模式**。

### B4. 模块白名单是手工维护吗？新增的 *.py 会漏吗？——**不存在"手工模块白名单"，不会漏模块，但存在别的缺口**

关键判断（与 brief 的预设不同，需纠正）：

- `make_release.py` 的第 2 步是 `for p in sorted(BASE.glob("*.py"))` —— **根目录所有 `.py` 自动进包**，只通过 `JUNK_PY_PREFIX`（补丁/一次性脚本前缀）**排除**，而非列白名单。
- brief 提到的 8 个"新增基础模块"（`persona.py`、`consistency.py`、`relationship.py`、`deliberate.py`、`turn_state.py`、`usage.py`、`voice_samples.py`、`lore_timeline.py`）**全部命中 glob、全部判定 "included-by-glob"**，没有一个撞上 `JUNK_PY_PREFIX`。**结论：这些模块不会漏进发布包。**

真正的缺口在**别处**：

| 缺口 | 位置 | 风险 |
|------|------|------|
| `JUNK_PY_PREFIX` 是**黑名单式前缀**，新写一个"该排除却忘了加前缀规则"的脚本，或命名不带这些前缀的一次性脚本，会被**误打进发布包** | `make_release.py:48-53` | 与"这两年长出的目录要靠黑名单补"是同类隐患，只是从目录层降到了文件名层 |
| `ROOT_ASSET_KEEP` 只认 `xilian_avatar` 等少数名字，新增头像/素材若命名不规范会漏带（无泄漏风险，仅功能缺口） | `make_release.py:57-60` | 低 |
| 依赖**没有被 `make_release.py` 声明**；它靠 `import` 时 `verify_install.py` 检查，无 `requirements_min.txt` 与实际 import 的一致性校验（`requirements_min.txt` 是手工钉死的） | — | 新增第三方依赖时可能漏写进 `requirements_min.txt` |
| `make_offline.py` 里 `PINNED` 列表与 `requirements_min.txt` **两处维护**，可能漂移 | `make_offline.py` PINNED vs `requirements_min.txt` | 中：PINNED 其实未被 pip_install 使用（实际用的是 `-r requirements_min.txt`），`PINNED` 是**死代码/陈旧注释** | 
| `make_offline.py` 与 `clean_offline.py` 的 `make_zip()` **重复实现**，两处 zip+sha256 逻辑，改一处漏一处 | 两文件 | 维护风险 |

---

## 第二阶段建议（等你回复"继续"再做，目前未动）

1. **隐私 A1 里挑中后修**：优先级建议——先 `video_text.py:28` 与 `voice_server.py:30`（运行态）、`config.py:103`（注释）；`tools/qq_*.py` 走环境变量；`_analysis/` 与 `_analysis/xilian_audit/` 因已在 gitignore、纯本地，可只清 `xilian_audit` 里的 UUID 或不改。
2. **打包脚本三件套**（三处都要）：
   - 失败清理：写 `.part` 临时文件，成功后原子 rename；`try/finally` 删除半成品 `.part` 与可能残留的旧 `.sha256`。
   - sha256 校验：抽一个公共 `write_sha256 / verify` 帮；生成后读回自检，"生成 + 校验"闭环。
   - `--dry-run`：打印"将拷 X 文件 / Y MB / 将生成 zip NAME"后退出，不写任何东西。
3. **tests/ 补 2~3 个失败路径测试**：断言（a）zip 中途失败时不残留半成品 zip；（b）`.sha256` 与 zip 内容一致、损坏后校验报错；（c）`--dry-run` 不产生任何文件。

以上均为**审计结论**，未改任何代码。等你说"继续"再动手。
