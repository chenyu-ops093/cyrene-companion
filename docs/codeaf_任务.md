# 交给 CodeAF 的任务说明

用的时候：在仓库根目录启动 CodeAF（`C:\Users\Administrator\myagent`），把下面「任务卡」整段贴进去。

---

## 任务卡（直接复制）

```text
你在一台 Windows 机器上，仓库根目录是 C:\Users\Administrator\myagent。
这是一个人格陪伴项目（Python 3.13 + Streamlit），已经有完整的自检脚本。

【硬性边界】
1. 只读这些：所有 *.py、*.md、tools/、tests/、.gitignore
2. 绝对不要读写：
   .env（API 密钥）、sessions.db、chroma_db/、her_days.json、heavy_lines.json、
   her_wants.json、her_small_things.json、books/、voice_ref/、backups/、dist/、
   .git/（不要改历史、不要 push）
3. 不要安装新依赖，不要联网下载
4. 不要动提示词文案（*.md 里的语气规则、prompt 快照）
5. 只允许改 tools/ 和 tests/ 下的文件；改别的要先问我

【第一阶段：只读审计，不要改任何文件】
目标：
A. 隐私审计
   - 扫全仓（含 tools/、tests/、docs/）里可能泄漏的个人信息：
     硬编码的 Windows 绝对路径、QQ 号、真实姓名/昵称、主机名、密钥形状（sk-…、SESSDATA=…）
   - 对每一条给出：文件:行号、命中的文本、为什么算泄漏、建议怎么改
B. 打包脚本的失败路径
   - 读 tools/make_release.py、tools/make_offline.py、tools/clean_offline.py、tools/scan_package.py
   - 列出：出错时会不会留下半成品 zip、有没有校验（sha256）、有没有 --dry-run、
     清单里漏了哪个新模块（比如最近新增的 *.py 是否都在白名单里）

输出：把结论写成 docs/audit_codeaf.md（只写这个文件），
      然后停下来，等我说"继续"。

【第二阶段（等我确认后再做）】
1. 修 A 里我挑中的隐私问题
2. 给三个打包脚本补：失败时清理半成品、生成并校验 sha256、--dry-run 参数
3. 补 2~3 个 tests/ 下的失败路径测试

【验收标准】
- python check.py 必须全绿（会跑语法检查、单元测试、离线自检 72 项）
- git diff 只包含 tools/、tests/、docs/audit_codeaf.md
- 每个改动一行说明"为什么"

先给我第一阶段的结果，不要动手改代码。
```

---

## 为什么这么写

**两阶段**：先只读审计、写一份报告，你确认后再改。它对仓库一无所知，直接改容易把打包流程改坏 —— 那个流程里有「排除 .env」「清空种子数据」这类安全逻辑，坏了会泄漏数据。

**明确禁区**：`sessions.db` / `her_days.json` / `heavy_lines.json` 是真实聊天和她的生活记录，它读不出重要性，删一条你就找不回来了。

**只允许改 tools/**：打包脚本错了还能重跑；`agent.py`、`context_builder.py` 错了她会立刻变样。

---

## 它大概会报什么（我的预判）

```
· tools/ 里还有写死的 C:\Users\Administrator\... 路径
· make_release 的模块白名单是手工维护的，新增的 *.py 可能没进去
· 三个脚本都没有 --dry-run，出错会留半成品
· .gitignore 里有些运行时状态文件是后补的
```

前两条要是真存在，正好是「发布包里缺文件 / 带上本机路径」的根因。

---

## 跑完拿回来之后

把它写的 `docs/audit_codeaf.md` 发我 —— 我帮你判断哪些是真问题、哪些是它不懂业务误报（比如它可能把 `sessions.db` 的路径当成"硬编码路径泄漏"，那其实是正常配置）。
