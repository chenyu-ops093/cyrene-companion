"""同一个问题，别问第二遍。

为什么
    她把"你前阵子说常做焦虑的梦，这回又说睡得挺好"这件事问了三遍。
    他不是没答（"最近好些啦""真的安稳了"），她换着说法又问一次。

做法
    把她最近几轮说过的话里的**问句**抽出来；
    这一轮如果又问了一个和旧的重复的问句（最长公共片段够长）就把这句删掉。
    只删问句，不动其它句子；删完如果只剩半句，就保留前面的陈述。

11-17 补的一层：**按话题记账**
    光比字面不够。"你希望人家一直叫你「伙伴」，还是也想叫你的名字呀？"
    和"你之前撒娇的时候，是想让人家叫你「妈妈」的呀"—— 一个字都不重，
    但就是同一件事（称呼）问了两遍。所以他答过之后，同一个话题
    （见 TOPIC_WORDS）3 天内不再问；账记在 meta 里，跨轮跨重启都算数。
"""

from __future__ import annotations

import json
import re
from datetime import date

# 句读之外，还要在"——"和"；"处断开：
# 否则"解释一大段——哪个记混了？"会被当成一个问句，一删全删（11-17 那次）。
_SPLIT = re.compile(r"(?<=[。！？!?])|(?=对了[，,])|(?<=——)|(?<=；)")
_Q = re.compile(r"[？?]\s*$")

# 一个话题的问法：问句里出现这些词，就算在问这件事
TOPIC_WORDS: dict[str, tuple[str, ...]] = {
    "称呼": (
        "称呼", "叫法", "昵称", "外号",
        "叫你", "叫我", "喊你", "喊我",
    ),
    "巧克力": ("巧克力", "甜食"),
}
# 光有"妈妈/老婆"还不够：他说"你妈妈还好吗"不是在谈称呼。
# 这几个词必须跟"叫/喊"一起出现，才算在谈称呼。
_ADDRESS_ONLY = ("妈妈", "老婆", "小笨涟", "小笨蛋")
_CALL_VERBS = ("叫", "喊")
_LEDGER_PREFIX = "ask_topic:"
DEFAULT_GAP_DAYS = 3          # 同一个话题，几天内不再问（问过一次就够了）


def _lcsub(a: str, b: str) -> int:
    a, b = str(a or ""), str(b or "")
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def questions(text: str) -> list[str]:
    """抽出一段话里的问句。"""
    out = []
    for s in _SPLIT.split(str(text or "")):
        s = s.strip()
        if s and _Q.search(s):
            out.append(s)
    return out


def _norm(s: str) -> str:
    return re.sub(r"[，。！？、~～…♪\s]", "", str(s or ""))


# ---------------------------------------------------------------- 话题账本
def topics_in(text: str) -> set[str]:
    """这段话在说哪个话题（只说问句也行，说整段也行）。"""
    t = str(text or "")
    out = {
        name
        for name, words in TOPIC_WORDS.items()
        if any(w in t for w in words)
    }
    # "叫人家妈妈" / "喊你老婆" 这种：称呼词 + 叫/喊
    if "称呼" not in out and any(w in t for w in _ADDRESS_ONLY) and any(
        w in t for w in _CALL_VERBS
    ):
        out.add("称呼")
    return out


def _ledger_key(owner: str) -> str:
    return _LEDGER_PREFIX + (owner or "local")


def _ledger(owner: str) -> dict:
    try:
        from session_store import store

        raw = store.get_meta(_ledger_key(owner))
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def note_asked(owner: str, text: str) -> None:
    """记下"这些话题她问过了"。写失败不影响对话。"""
    topics = topics_in(text)
    if not topics:
        return
    led = _ledger(owner)
    today = date.today().isoformat()
    for t in topics:
        led[t] = today
    try:
        from session_store import store

        store.set_meta(_ledger_key(owner), json.dumps(led, ensure_ascii=False))
    except Exception:
        pass


def asked_recently(owner: str, topic: str, days: int = DEFAULT_GAP_DAYS) -> bool:
    """这个话题最近问过吗？"""
    return _recent_in(_ledger(owner), topic, days)


def _recent_in(led: dict, topic: str, days: int = DEFAULT_GAP_DAYS) -> bool:
    stamp = str((led or {}).get(topic) or "")[:10]
    if not stamp:
        return False
    try:
        return (date.today() - date.fromisoformat(stamp)).days < max(1, int(days))
    except Exception:
        return False


def drop_repeated_questions(
    answer: str,
    history: list | None,
    min_overlap: int = 6,
    settled: list[str] | None = None,
    owner: str | None = None,
    days: int = DEFAULT_GAP_DAYS,
) -> tuple[str, str]:
    """把"和最近几轮问过的重复"的问句删掉。返回 (新文本, 被删的问句)。

    settled：已经确认过的话题（"亲密愿望：伴侣关系和一起睡都算"这种）。
             问句里只要提到这些话题，也算旧话重提 —— 她就是这样反复核对同一件事的。
    owner  ：给了就查话题账本：同一个话题 3 天内问过，这一轮也别再问。
    """
    old: list[str] = []
    for h in list(history or [])[-8:]:
        if isinstance(h, dict) and h.get("role") == "assistant":
            old.extend(questions(str(h.get("content") or "")))
    # 注意：不能因为"历史里没有问句"就直接返回 —— settled / 话题账本也要用上
    if not old and not settled and not owner:
        return answer, ""
    olds = [_norm(x) for x in old]
    settled_norm = [_norm(x) for x in (settled or []) if _norm(x)]
    led = _ledger(owner) if owner else {}
    kept: list[str] = []
    dropped = ""
    for s in _SPLIT.split(str(answer or "")):
        seg = s.strip()
        if not seg:
            continue
        if _Q.search(seg):
            cur = _norm(seg)
            # 短问句（"哪个记混了？"）去掉标点只有 5 个字，够不到 6 的门槛 —— 完全一样就算重复
            # 别太狠：除了"有 6 个字一样"，还要求相似度占这句的一半以上，
            # 或者就是原样重复。沾边不删 —— 说过的话换个说法是允许的。
            def _same(o: str) -> bool:
                if not o:
                    return False
                if len(cur) <= 8 and cur == o:
                    return True
                n = _lcsub(cur, o)
                return n >= max(min_overlap, int(len(cur) * 0.5))

            hit_old = any(_same(o) for o in olds)
            # 短问句（"是改了吗？"）跟旧问句重合不到 6 个字，但只要提到已确认的话题就算
            def _grams(x: str) -> set[str]:
                return {x[i : i + 2] for i in range(len(x) - 1)}

            _cg = _grams(cur)
            hit_settled = any(
                _lcsub(cur, s) >= 4 or len(_cg & _grams(s)) >= 3 for s in settled_norm
            )
            # 同一个话题问过了一遍：换个说法也不问（"叫你伙伴" / "叫你妈妈"）
            hit_topic = any(_recent_in(led, t, days) for t in topics_in(seg))
            if hit_old or hit_settled or hit_topic:
                dropped = seg
                continue
        kept.append(seg)
    return "".join(kept).strip(), dropped
