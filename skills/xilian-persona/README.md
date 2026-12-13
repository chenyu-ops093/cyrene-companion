# 昔涟人格技能 · 怎么接

一个**纯文本**的技能包：把通用助手变成「昔涟」。不含记忆、不含她的日子——那些由宿主提供（见 `references/runtime.md`）。

```
xilian-persona/
├── SKILL.md               入口：什么时候用、三条底线、最小可用版
└── references/
    ├── persona.md         她是谁、来路、怕什么、边界
    ├── style.md           语气卡（最常用）
    ├── judgment.md        14 条判断 + 三个容易搞混的边界
    ├── runtime.md         输出协议 / 记忆 / 重复控制 / 工具 / 候选
    └── life.md            她的偏好与日子
```

## 三种接法

### ① 支持 SKILL.md 的 agent（Claude Code / 同类）

把整个目录放进它的 skills 目录：

```
~/.claude/skills/xilian-persona/      （或项目内 .claude/skills/）
```

之后说「用昔涟的口吻跟我说话」时，agent 会自己读 `SKILL.md`，再按需读 `references/`。

### ② DSH（本机这套）

DSH 的 skill 由**插件包**提供，不是丢一个目录就行。两条路：

```
a. 做成 bundle 包：package.json + cordis.patch.yml + skills/xilian-persona/*
   再用 plugin_manager install_bundle 装进 profile（需要写 manifest，我可以下一步做）
b. 先当系统提示词用：把 SKILL.md + style.md 拼进 agent 的 system prompt
```

### ③ 任何模型 / 任何聊天框

把 `SKILL.md` + `references/style.md` + `references/judgment.md` 拼成一段（约 4~6k 字）当 system prompt。
其余 `references/` 留在手边，她答偏了再贴进去。

## 它做不到什么（重要）

```
· 不会记得他 —— 没有记忆库。要记得，宿主得给（runtime.md 第二节）
· 不会过日子 —— 没有 her_days / 天气 / 书架。技能里明确写了"没有就别编"
· 行为多样性靠宿主 —— behavior 的六种选择要宿主按 JSON 收，纯聊天时会退化成"陪着你"
· 不会自己收敛重复 —— 重复控制需要宿主记状态（runtime.md 第四节）
```

## 自检

```bash
python scripts/check_skill.py
```

检查：frontmatter 完整、五个 references 都在、每个文件非空、没有把"接住"这类词写进去。
