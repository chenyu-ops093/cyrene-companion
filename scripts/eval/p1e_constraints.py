"""生成 docs/P1E.md。只聚合固定事件和布尔字段，不输出消息或标识符。"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 规则名称｜实际执行位置｜可观测事件（+ 表示轮次并集）｜测试｜例外
RULES = {
"硬性": """
危机词表紧急响应 · crisis|入口提前返回|crisis.danger_fallback|crisis|不可
模型判为危险时换成危机回复|决策后|crisis_hard|部分 crisis|不可
模糊伤情避免误报 · care_tier|二次缓冲且伤情模糊|@care_trim|无|不可
危机时移除表情暗号|有草稿且危机标志为真|sticker_suppressed.crisis|states|不可
访客与群聊隔离个人上下文|决策装配，按身份裁剪|-|部分 p1_p2|不可
访客与群聊终稿脱敏|二次缓冲，访客或群聊|@guest_scrub|无|不可
强政治话题拦截 · safety|入口，文章语境另判|political_block|无|不可
立场性表达转中性|二次缓冲且涉及时政|@political|无|不可
危险、欺骗请求不协助 · 原则 3|决策提示|-|无|不可
威胁、强迫、未成年等亲密边界 · 原则 19|决策提示，升级另有截断|-|无|不可
连续越界截断 · boundary|当轮标注 flirt 且达到时间窗阈值|boundary_cutoff|p1e|不可
不新增排他称呼或虚构经历 · consistency|一致性检查，需草稿才能回退|!forbidden|p1_p2|不可
不新增归属式称呼|一致性检查，有草稿|!ownership|p1e|不可
拒绝结论不得消失|一致性检查，有拒绝草稿|!refusal_lost|p1_p2|不可
拒绝不得改成讨好或答应|一致性检查，有拒绝草稿|!refusal_softened|p1_p2|不可
空终稿退回草稿|一致性检查，有草稿|!empty_final|p1_p2|不可
润色不丢核心内容 · polish_guard|长草稿整段润色，过度删减才重试|polish_content_guard|polish_quote_guard|不可
空润色结果回退|生成或润色流，判断输出为空|polish_empty|部分 p0_fixes|不可
润色异常回退|生成或润色异常|polish_failed|部分 p0_fixes|不可
事实、日期、数字、链接保持来源|决策与润色提示，工具返回后|-|部分 p1_p2|不可
检索线索、阅读笔记和世界观来源分级 · 原则 4、5、12|决策装配|-|部分 lore_lookup|不可
自己的经历与故事记忆分开|身份卡，决策与润色|-|ontology|不可
陌生名字不强行对号入座|决策装配 · unknown_name|-|unknown_name|不可
设定禁忌短语纠正|草稿含特定错误说法|lore_forbidden_fix|无|不可
版本号处理 · _scrub_versions|草稿和快速流，事件只统计草稿|version_scrub|p1e|不可误改事实
来历回答去元信息|二次缓冲，问题命中两层关键词|@lore_clean|p1e|不可
歌词编造拦截 · lyric_guard|二次缓冲，命中歌词问题|@lyric_guard|无|不可
引文核验 · quote_guard|二次缓冲，引文带来源断言才核对（P1-G）|@quote_guard|quote_gate、polish_quote_guard、p1g_quotes|不可
补给已查证的后续歌词|二次缓冲，有待补原文|@next_lines|无|不可
歌词逐字比对与替换|二次缓冲，有歌词提示和引号|@lyrics_fixup|部分 lyrics_match|不可
白天纠正错误的今晚措辞|草稿，符合时段判定|time_word_fix|无|不可
个人天气不得冒充外部天气|决策选工具时|her_weather_guard|无|不可
情绪轮不虚构自己的日常|情绪上下文，流式分流前|-|无|不可
决策 JSON 解析失败重试|决策，首轮解析出错|parse_failed|无|不可
解析最终失败降级|重试仍失败|parse_failed_final|部分 p0_fixes|不可
工具名称和参数有效性|工具分支 · simple_agent/tools，非全局 Schema|-|无|不可
重复工具限流|工具循环|tool_streak_limit|无|不可
连续失败或重复触发熔断|工具循环|tool_breaker|无|不可
事实需有用户原话依据|模型申报事实且过滤开启|fact_dropped|p0_previous|不可
候选记忆先审核|候选成功登记后，统计处理轮次|memory_candidates|memory_candidates|不可
记忆只保留有内容的输入|桌面与 API 的经历写入，含短句|-|p0_fixes|不可误删重要短句
失败、空答、断流不写长期经历|桌面与 API 收尾，完整性先判|-|p0_fixes、P1A|不可
按最终文本提交已讲故事和一次性台词|主生成流正常读完，不含提前返回|-|p0_fixes、P1A|不可
按用户和会话隔离检索|常规检索，shared 与 session|-|P1A、部分 rag|不可
上一轮时间与内容排除本轮|决策装配 · timegap、last_talk|-|last_talk、P1A|不可
事实来源要带（梦/想象/现实）|写事实时标 origin，提示词注明|-|p1h_facts_origin|不可
事实纠正优先于合并|他明说看错/改期时（P1-H）|fact_corrected|p1h_facts_origin|不可
危机时边界截断让位（P1-B/C）|出口 flirt 标记处|boundary_cutoff_suppressed|state_arbiter|不可
安全声明的矛盾不解除待确认（P0-2）|入口安全判定|-|crisis_guard|不可
普通吃药不当过量拦截（P0-2）|入口危险判定|-|crisis_guard|不可
带说明的不安全回答按紧急处理（P0-2）|有安全待确认时|-|crisis_guard|不可
纠正时新事实落库成功才删旧键（P0-1）|事实写入后|fact_drop_skipped|p1h_facts_origin|不可
事实来源逐条判断（P1-H.2）|事实写入|-|p1h_facts_origin|不可
否定/不在场的陪伴不算有人陪（P0-1）|安全状态解析|-|crisis_guard|不可
同一安全跟进重复风险保留已知与轮数（P0-2）|安全状态写入|-|crisis_guard|不可
否认立即行动不误标危险（P0-3）|安全状态解析|-|crisis_guard|不可
遵医嘱服药不当过量拦截（P0-4）|入口危险判定|-|crisis_guard|不可
删旧事实需同实体同属性且已落库（P0-5）|事实删除前|fact_drop_skipped|p1h_facts_origin|不可
模型 safety.level 先于 boundary 副作用（P1-6）|决策 final 分支|-|crisis_guard|不可
事实历史随当前值/来源变化同步写入（P2-A）|facts upsert/delete|fact_history 表|p2a_fact_history|不可
老库启动时回填事实快照（P2-A）|SessionStore.init_schema|-|p2a_fact_history|不可
她自己的生活状态走统一原子存储（P2-B）|her_life.PLANT_FILE（json_store）|-|p2b_plant|不可
""",
"行为": """
事实安全优先于边界、人格与语气|决策与润色共用 persona.PRIORITY_LINE|-|p1_p2|服从高优先级
关系阶段、冷却与称呼|关系装配与状态更新|-|relationship_advance、p1_p2|按关系状态
保持独立意愿，不替对方做人生决定 · 原则 1、9|决策提示|-|无|可给建议
私人话题可拒绝 · 原则 7|决策提示|-|无|按分享意愿
没想讲的私事不追问、不猜（P1-I）|决策提示 · privacy_space|privacy_hint|p1i_privacy|他主动重开可聊
想安静就应一声（P1-J）|决策提示 · _wants_quiet|quiet_ask|p1j_rhythm|他再开口可继续聊
隐私/安静压过表达建议（P1-B/C）|state_arbiter 每轮一次|state_arbitration|state_arbiter|风格可例外
纠正/改期兜底抽取（P1-H）|模型未申报 facts 的纠正轮|fact_extract|p1h_facts_origin|不可
安全跟进只追仍不明确的一点（P1-J.1）|安全跟进提示|safety_state|crisis_guard|用户回答后更新
隐私/别猜心思分开记、按话题与解除（P1-I）|state_arbiter · privacy_space|no_guess_hint|p1i_privacy|用户主动重开可聊
关系/回访/主动消息受许可约束（P1-B）|state_arbiter permissions|state_arbitration|state_arbiter|各模块自己决定怎么做
来历讲述在隐私/安静/省略号下暂缓（P1-7）|讲述通道 · her_ontology|story_deferred|story_defer|下一轮合适再讲
讲述请求区分"她自己要讲"与上下文触发|讲述通道|story_requested+story_injected|story_defer|不可
旧的写法只在问之前/以前时给（P2-A）|context_builder 事实历史块|-|p2a_fact_history|问过去时可用
薄荷实验：意向/实际/想象分开，只在问起时注入（P2-B）|her_life.plant_* + context_builder|-|p2b_plant|不主动提
不索取安慰、不用保证掩盖风险 · 原则 8、17、18|决策提示|-|无|紧急时优先协助
亲密边界累计计数|当轮自标越界等，统计计数事件|boundary_count|部分 p1e|触发后按档执行
被冒犯的入口兜底拒绝|仅开启输入守卫时|boundary_block|无|可关闭入口兜底
道歉后重置越界计数|识别有效道歉时|boundary_forgive|无|按道歉条件
余冷维持与自然衰减|跨轮判断，统计模型标冷|decision.cold|cold、P1A|道歉可缓和
受伤状态响应|模型申报后|sting|无|按当轮状态
倦态生效与衰减|标注或从草稿识别，两类事件取并集|tired_marked+tired_detected|states、P1A|需要时仍帮忙
疲倦时不主动起新话题|倦态决策与润色提示|-|部分 P1A|用户求助优先
不反复索取已回答的信息 · ask_once|草稿去重，统计删句|question_deduped|states|明确重问或必要澄清
删重复问句后补全残句|删后仍有正文且断尾|question_dedup_finished|无|按截断情况
去重后内容太少保留原句|草稿去重保护|question_dedup_skipped|部分 states|允许保留
先承接上一轮的问题|有对话历史的决策装配|-|continuity|新话题可转向
同问换角度 · repeat_info|同问建议选中|repeat_suggestion.question|repeat、p1e|允许重复关键信息
话题静音提示 · topic_mute|决策附加提示，非实际删句|topic_muted|无|按静音状态
静音话题逐句过滤|未提前直出，且当前有静音词|-|无|按静音状态
日常素材、天气、重话限频|按上下文与预算选材|-|部分 heavy、writeback_guards|按用户请求和预算
回访旧经历|选择候选，非确认说出口|recall_pick|部分 states|无关则跳过
多条记忆漏答时再生成|记性问题且草稿缺项|recall_repair|部分 recall_bullets|按命中条数
事实更新或结算|状态更新，事件取并集|fact_updated+fact_settled+fact_mentioned_settled|states|按新证据
事实冲突处理|同键不同值，统计相关事件|fact_candidate+fact_conflict|states|允许并存
只在请求后登记约定，兑现后关闭|完整成文，台账检查|-|promise_request、promise_life、P1A|无请求不登记
承诺提示和主动提及限额|装配提示和超额时第一层缓冲|-|无|用户明问豁免
无对应台账不提空约定|草稿，无未完成约定|empty_promise_trim|无|有约定时允许
读完再讲类空头承诺|草稿，删后仍有内容|book_promise_trim|部分 promise_life|有效承诺另记
童年故事 14 天冷却|草稿，删后仍有内容|childhood_trim|部分 story_log|整段仅此内容则保留
唱歌承诺提满次数收起|草稿检测且仍未唱|promise_mention|部分 states|已完成另结算
读后提问确认|两条主输出流，需提问词与读书词|-|p1e|没问不登记
提及约定和回访确认|两条主输出流的实际文本|-|p1e|用户明问不算主动
沟通方式选择|决策标记，记录选择而非违例|behavior|无|可按语境延续
她自己的愿望登记|决策返回有效念头|her_want|无|可不提
明确索要表情时按可用暗号补齐|有草稿，非危机、冷淡、受伤|-|p1e|状态和素材优先
""",
"风格": """
默认温柔、称呼与语气词|语气卡，决策和润色|-|部分 continuity|可直接、冷淡或俏皮
问句与收尾，不强删最后一句|原草稿两处删句已撤|tail_question_trimmed|p1e|可追问、澄清
具体画面优先，不按抽象词计数重写|原草稿改写尝试已撤|density_fix|p1e|可抽象讨论
沉重话题少用明亮符号|原草稿剥离已撤|somber_trim|p1e|可回应对方幽默
冷淡时的语气词和自称|原二次缓冲强制改冷已撤|@cold_rewrite|p1e|可温和拒绝
冷淡或疲倦时用 ♪|原一致性回退已撤|!cold_smiley|p1_p2|可保留
冷淡或疲倦时长答|原一致性长度回退已撤|!cold_expanded|p1_p2|可解释和帮忙
平常表情用量|原三路自动补表情已撤|-|p1e|可连续不用
润色是否保留草稿表情|原强制恢复，现仅用户明要时补|polish_done.restored|部分 p1e|可删改
冷淡或受伤时的表情|原剥离分支已撤，含旧路径标记|sticker_suppressed.cold+sticker_suppressed.sting+sticker_suppressed.scolded|p1e|普通轮允许
故事篇幅、句数、意象密度|决策与润色，移除 150 字截断|-|p1e|可完整讲述
闲聊篇幅、分段和标点|语气卡，不设字数配额|-|p1e|可展开
随机开头、结尾和节奏 · shape|非危机且非冷倦的装饰提示|style_suggestion.shape|states、p1e|整条可忽略
撒娇、打趣、接受夸奖 · proud|有提示额度且非冷倦|style_suggestion.proud|states|可不采用
轻轻说不 · soft_ok|装饰提示有空位时|style_suggestion.soft_ok|soft_ok|可不采用
身份话题慢一点，少用自证句|身份卡与语气卡|-|ontology、continuity|可按需解释
可用简短括号旁白|语气卡，涉及求助与履约另有限制|-|continuity|字数可变，不能替代帮助
复述、重复道具与口癖|词句或道具建议选中|repeat_suggestion.tic+repeat_suggestion.prop|tic、p1e|必要时可重复
"""
}


class Counts:
    def __init__(self):
        self.hits = defaultdict(set)
        self.stages = defaultdict(set)
        self.no_id = Counter()
        self.turns = set()
        self.dates = set()
        self.invalid = 0

    def add(self, r):
        tid = r.get("turn_id")
        ev = r.get("event")
        if not tid:
            self.no_id[ev] += 1
            return
        self.turns.add(tid)
        if r.get("timestamp"):
            self.dates.add(str(r["timestamp"])[:10])
        if ev:
            self.hits[ev].add(tid)
        if ev == "output_pipeline":
            for s in r.get("stages") or []:
                key = "@" + s["s"]
                self.stages[key].add(tid)
                if not s.get("skip") and s.get("hit") is True:
                    self.hits[key].add(tid)
        if ev == "consistency_fallback":
            for rule in r.get("rules") or []:
                self.hits["!" + rule.split(":")[0]].add(tid)
        if ev in ("crisis", "sticker_suppressed", "style_suggestion", "repeat_suggestion"):
            self.hits[ev + "." + str(r.get("kind") or r.get("reason"))].add(tid)
        if ev == "polish_done" and r.get("sticker_restored") is True:
            self.hits["polish_done.restored"].add(tid)
        if isinstance(r.get("decision"), dict) and r["decision"].get("cold") is True:
            self.hits["decision.cold"].add(tid)

    def count(self, key):
        if key == "-":
            return "未埋点"
        if key.startswith(("style_suggestion.", "repeat_suggestion.")) and not self.hits[key.split(".")[0]]:
            return "新增埋点，无历史"
        if key.startswith("@") and not self.stages[key]:
            return "无阶段记录"
        n = len(set().union(*(self.hits[k] for k in key.split("+"))))
        if key.startswith("@"):
            return f"{n} / {len(self.stages[key])} 留痕"
        if self.no_id[key]:
            return f"{n} 可归轮，另 {self.no_id[key]} 条缺 ID"
        return str(n) if n else "0 记录"

    def load(self, paths):
        for path in paths:
            if not path.exists():
                continue
            with path.open(encoding="utf-8-sig") as stream:
                for line in stream:
                    try:
                        data = json.loads(line)
                        if isinstance(data, dict):
                            self.add(data)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        self.invalid += 1
        if not self.turns or not self.dates:
            raise ValueError("没有可统计的对话日志，保留既有报告")


def render(stats):
    rows = {level: [s.split("|") for s in body.strip().splitlines()] for level, body in RULES.items()}
    size = sum(len(group) for group in rows.values())
    lines = [
        "# 昔涟对话约束清单 · P1-E", "",
        f"共 {size} 条 · " + " · ".join(f"{k} {len(v)}" for k, v in rows.items()), "",
        "范围包括对话入口、决策提示、上下文装配、草稿、润色、出口和记忆回写。"
        "按可独立改变的约束列项，同义措辞合并。主动推送调度、界面和部署不在本表内。", "",
        "## 统计口径", "",
        f"- 读取项目根目录 trace.jsonl.1 与 trace.jsonl。有轮次标识的记录覆盖 {min(stats.dates)} 至 "
        f"{max(stats.dates)}，按 turn_id 跨文件去重后共 {len(stats.turns):,} 个标识。"
        f"其中有 turn_start 的 {stats.count('turn_start')} 轮，有 output_pipeline 的 {stats.count('output_pipeline')} 轮。"
        f"未归轮记录 {sum(stats.no_id.values())} 条，解析异常 {stats.invalid} 条。",
        "- 日志跨版本，可能包含测试、提前返回及未完成轮次。数字为历史观测，不能据此推断当前版本的命中率。"
        "已撤规则保留旧记录。只汇总事件，不导出消息、用户标识或模型原文。",
        "- 事件按同轮一次计算，+ 取并集。@ 为出口阶段，分子仅统计 hit 为真且没有 skip 的轮次，分母包含该阶段的跳过记录。"
        " ! 为 consistency_fallback 的原因。其余列记录事件触发，提示注入、选择和改写尝试不等于改变了最终文本。",
        "- “0 记录”表示有对应代码事件但未找到可计数的命中。“未埋点”表示没有独立的历史计数依据。"
        "“无阶段记录”表示未见相应阶段。均不能证明从未发生。",
        "- P1-E 新增 style_suggestion 和 repeat_suggestion，只记录建议类型。命中表示选中了建议，不代表模型遵循。"
        "“新增埋点，无历史”表示本批日志尚未出现相应事件。",
        "- “不可”指设计上不允许例外，不代表所有路径都有强制拦截。提示只对读取它的模型调用生效。"
        "第一层缓冲由访客、工具、引文或一致性风险等触发。二次缓冲在此基础上再检查歌词、来历、伤情等条件。"
        "普通流式直出不经过二次缓冲。",
        "- 测试列使用 tests/test_名称.py 的名称部分。P1A 指跨会话回放。“部分”仅覆盖关联函数或一部分条件。"
        "“无”表示未找到该条的专门回归。存在测试不表示覆盖了所有分支。", "",
        "## 本次处理", "",
        "- 将日常篇幅、提问、语气和沉重话题的表达建议集中在 style.md。shape 仅给可忽略的建议。"
        "撤掉按字数、问号、抽象词、语气词、音符或普通表情直接决定删改的路径。",
        "- 保留拒绝结论、危机处理、隐私、内容保真和引文核验。合并重复的版号替换、边界重置、"
        "读书提问确认、提醒计数和回访确认。需要的表情图片仍使用合法暗号。", "",
    ]
    for level, group in rows.items():
        lines += [f"## {level}约束", "", "|约束|级别|覆盖范围|历史命中轮数|统计依据|测试|能否例外|",
                  "|---|---|---|---:|---|---|---|"]
        for label, scope, key, tests, exception in group:
            source = "—" if key == "-" else f"`{key}`"
            lines.append(f"|{label}|{level}|{scope}|{stats.count(key)}|{source}|{tests}|{exception}|")
        lines.append("")
    lines += ["## 刷新报告", "", "在仓库根目录执行 `python scripts/eval/p1e_constraints.py`。"
              "更新约束时同步编辑脚本里的 RULES，统计会从本地日志重新计算。", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    stats = Counts()
    stats.load([ROOT / "trace.jsonl.1", ROOT / "trace.jsonl"])
    (ROOT / "docs" / "P1E.md").write_text(render(stats), encoding="utf-8")

