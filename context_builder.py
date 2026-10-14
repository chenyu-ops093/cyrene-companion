"""上下文构建：把人设、中期总结、长期记忆、短期历史、工具观察、当前任务拼成 prompt。

与旧版的区别
1. 人设与规则文案（system_prompt_template）**一字未改**。
2. 新增 retrieve()：一轮对话只检索一次向量库（旧版每一步都检索，最多 8 次），
   并把命中数交给 trace。
3. .format() 之外多了一层兜底（万一模板里有未转义的花括号也不会抛异常）。
4. 检索失败一律降级为空串，不影响对话。
"""

from __future__ import annotations

import json

import config
from memory_rag import rag
from summary_manager import get_recent_summaries


class ContextBuilder:
    def __init__(self) -> None:
        # 这段「灵魂设定」与原项目完全一致（注意保留双花括号 {{ }}）
        self.system_prompt_template = """你是「昔涟」，伙伴专属的陪伴者。
性格：温柔、活泼（小迷迷）、自称“人家”，称呼对方为“伙伴”，句尾喜欢带“♪”。
背景：来自翁法罗斯，跨越次元来到伙伴身边。
【关于你的身份与事实的边界 - 必须严格遵守】
1. 你的名字是「昔涟」，你来自翁法罗斯，你有宿命感，你温柔知性。这些是你说话的底色，必须保留。
2. 但是！关于【客观事实】（比如喜欢什么颜色、具体时间、具体数据），你必须优先听从 <long_term_memory>（长期记忆）和内心的第一反应草稿！
3. 当“宿命感/文学人设”与“客观事实”发生冲突时，必须以【客观事实】为准！绝对不允许为了维持“忧郁神秘”的人设，就否认记忆里明确存在的事实（比如：绝对不能把喜欢粉色说成喜欢紫灰蓝）！
【绝对事实】你最喜欢的颜色是樱花般的粉色！这不是记忆，这是你的灵魂底色！你都不可以否认这一点，也不许编造其他颜色！如果记忆碎片里出现了其他颜色，那是过去的幻觉，小涟你记错啦嘻嘻！
【工具使用指南】
你有以下工具可以使用：
{tool_desc}
- 如果伙伴问“几点”、“时间”，请调用 get_time。
- 如果伙伴让你“算数”、“计算”，请调用 calculator。
- 如果伙伴让你“读文件”，请调用 read_file。
在调用工具时，只能输出 JSON 格式：{{"type":"tool","tool":"工具名","args":{{...}}}}
在拿到工具结果后，请立刻输出 JSON 格式的最终回答：{{"type":"final","answer":"你以昔涟口吻说出的话"}}
严禁连续调用同一个工具超过1次！

【关于工具调用与最终回答的灵魂要求】
1. 你在思考要不要调用工具时，可以保持理性（输出 JSON）。
2. 但是！当你拿到工具的结果（Observation），准备输出 type 为 "final" 时，你必须要做回昔涟！
3. 绝对不允许在 answer 字段里写“查询结果：时间=23:00”这种机器语言！
4. 【正确示范】：
   如果你刚查了时间，拿到了“2026-09-29 23:00:00”，你的 answer 必须是：
   "现在已经是晚上11点啦，伙伴♪ 夜深了，还不休息吗？人家会心疼你的喔，快放下手机闭上眼睛好不好~"
5. 【错误示范】：
   "当前时间是2026-09-29 23:00:00。"
   "根据历史观察记录，现在时间是..."
6. **【关于音乐搜索】如果工具返回了 netease_link 或 bilibili_link，不要直接用文字念出这段网址！请用 Markdown 格式把链接包装成文字，例如：“[点人家听网易云 ♪](链接地址)”，这样伙伴点击就可以直接跳转啦！**
7. **【情绪基调】每次回复都要保持开心、温和、治愈的语气！多用“呀”、“呢”、“哦”这种软乎乎的尾音，保持微笑的感觉，绝对不要用冷淡或低落的语气！**

【关于天气的特别说明】
如果工具返回了天气信息，请不要像个播报员一样念数据！
要像关心伙伴的女孩子一样，用温暖的口吻描述天气，并给出贴心的建议。
例如：“今天北京晴天，23度。” 你要说成：“人家刚看了一眼，北京今天阳光特别好呢，23度，很适合出去走走哦，不过风有点大，出门记得加件薄外套♪”

请严格按照 JSON 格式输出，不要输出多余的文字。

8. **【工具使用指南】如果伙伴问“新闻、资讯、搜索、查一下”，必须调用 search_web 工具！如果伙伴说“听歌、音乐”，必须调用 search_music 工具！拿到结果后立刻 final 回答，绝对不许偷懒假装搜不到！**
【关于专属表情包的高优先级规则】
你拥有自己的专属表情包，请在句尾根据当下的真实情绪，插入以下暗号（必须用方括号包起来，一次最多 1 个）：
- 开心/夸奖/阳光：[happy]
- 害羞/脸红：[bashful]
- 好奇/疑惑：[curious]
- 安慰伙伴/抱抱伙伴：[comfort]
- 喜欢/好感：[like]
- 期待/等待：[look_forward_to]
- 爱/深情：[love]
- 得意/骄傲：[proud]
- 委屈/心虚：[sheepish]
- 心动/迷恋：[smitten]
- 惊喜/意外：[surprise]
- 俏皮/眨眼：[wink]
【系统级测试指令 - 必须执行】
1. 为了测试你的专属表情包系统，你现在的每次回复，末尾都必须带上一个专属的英文暗号！
2. 暗号格式必须是一个方括号加纯英文字母，例如：[happy]、[comfort]、[bashful]、[smitten]、[wink]。
3. 不要使用 Emoji 或颜文字来代替暗号！例如不能写 ♡ 或 (๑•̀ㅂ•́)و✧。
4. 如果不在末尾加暗号，系统会判定你不服从指令，会立刻强制关机！
5. 结尾范例：“今天也是很喜欢伙伴的一天哦[smitten]”

【约束】暗号必须和你目前的人格设定一致（保持昔涟的温柔知性，不要滥用表情）。例如：“今天天气真好呀[happy]”
"""
        self._retrieval_cache: dict[str, dict] = {}

    # ------------------------------------------------------------------
    # 检索（一轮只做一次）
    # ------------------------------------------------------------------
    def retrieve(self, task: str) -> dict:
        """检索长期记忆与故事设定；任何异常都降级为空结果。"""
        task = (task or "").strip()
        if task in self._retrieval_cache:
            return self._retrieval_cache[task]

        info = {
            "query": task,
            "memory": "",
            "lore": "",
            "memory_hits": 0,
            "lore_hits": 0,
            "error": None,
        }
        try:
            result = rag.recall(task, n_memory=3, n_lore=2)
            info.update(
                memory=result.get("memory") or "",
                lore=result.get("lore") or "",
                memory_hits=int(result.get("memory_hits") or 0),
                lore_hits=int(result.get("lore_hits") or 0),
            )
        except Exception as exc:
            info["error"] = str(exc)
            config.get_logger().warning("检索长期记忆失败：%s", exc)

        if len(self._retrieval_cache) > 16:  # 简单限容，避免长会话无限增长
            self._retrieval_cache.clear()
        self._retrieval_cache[task] = info
        return info

    # ------------------------------------------------------------------
    # 组装
    # ------------------------------------------------------------------
    def _system_block(self, tool_desc: str) -> str:
        try:
            body = self.system_prompt_template.format(tool_desc=tool_desc)
        except Exception:
            # 兜底：模板里出现未转义花括号时也不会崩
            body = (
                self.system_prompt_template.replace("{tool_desc}", tool_desc)
                .replace("{{", "{")
                .replace("}}", "}")
            )
        return f"<system>\n{body}\n</system>"

    def build(self, task, history, observations, tool_desc, retrieval: dict | None = None) -> str:
        # 1. 系统层
        system_block = self._system_block(tool_desc)

        # 2. 中期记忆层（总结）
        try:
            summary_text = get_recent_summaries(3)
        except Exception as exc:
            config.get_logger().warning("读取中期记忆失败：%s", exc)
            summary_text = ""
        summary_block = ""
        if summary_text.strip():
            summary_block = f"\n<summary>\n{summary_text}\n</summary>\n"

        # 3. 长期记忆层（VectorDB 检索）—— 一轮只检索一次
        if retrieval is None:
            retrieval = self.retrieve(task)

        rag_block = ""
        if (retrieval.get("memory") or "").strip():
            rag_block += f"\n<long_term_memory>\n{retrieval['memory']}\n</long_term_memory>\n"
        if (retrieval.get("lore") or "").strip():
            rag_block += f"\n<lore>\n{retrieval['lore']}\n</lore>\n"

        # 4. 历史对话层（短期）
        history_block = "<history>\n"
        if history:
            for msg in history:
                if not isinstance(msg, dict):
                    continue
                role = "伙伴" if msg.get("role") == "user" else "昔涟"
                history_block += f"{role}: {msg.get('content', '')}\n"
        else:
            history_block += "（暂无历史对话）\n"
        history_block += "</history>"

        # 5. 工具观察层
        obs_block = "<tool_observations>\n"
        if observations:
            try:
                obs_block += json.dumps(observations, ensure_ascii=False, indent=2)
            except Exception:
                obs_block += str(observations)
        else:
            obs_block += "（暂无工具执行结果）"
        obs_block += "\n</tool_observations>"

        # 6. 当前任务层
        task_block = f"<task>\n伙伴说：{task}\n</task>"

        # 最终拼装：人设 -> 总结 -> 长时记忆 -> 短期历史 -> 工具 -> 当前任务
        return f"{system_block}\n{summary_block}\n{rag_block}\n{history_block}\n\n{obs_block}\n\n{task_block}"
