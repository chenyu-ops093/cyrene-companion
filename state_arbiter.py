"""每轮一次的有效状态（旧 P1-B/C/D 的落地）：谁说了算、谁被压下去。

不新增情绪维度。只把已有状态——危机、他没想讲的私事、他想安静、她的余冷、她的倦、
边界、表达建议——按 persona.PRIORITY_LINE 的次序排一次，算出本轮"生效"的集合，
供决策提示与润色共用；出口层的硬规则（危机拦截、边界截断、一致性守卫）仍按各自
条件在出口生效——这里不替它们决定，只保证提示和状态不互相打架。

优先级（与 persona.PRIORITY_LINE 一致）：
    安全/危机 > 他的隐私与安静请求 > 她的余冷 > 倦 > 表达建议

它同时负责只做一次的推进（tired.tick / proud.tick），避免工具多步重复推进状态。
记录只写状态名与抑制原因，不写私事原文。返回值里的 text/hints 是提示词文字。
"""

from __future__ import annotations

_QUIET_WORDS = (
    "想安静", "安静一会儿", "安静一会", "想静静", "让我静静",
    "想一个人待", "先别说话", "别问了", "有点烦，不说原因",
)


def wants_quiet(task: str) -> bool:
    """他说想安静 / 暂时不想说了吗。"""
    t = str(task or "")
    return any(w in t for w in _QUIET_WORDS)


def _record(record, event):
    if record:
        try:
            record(event)
        except Exception:
            pass


def resolve(owner=None, session_id=None, task="", crisis_level="", record=None) -> dict:
    """算这一轮的有效状态。只调用一次（react 每轮开头 / _build_turn_deco 兼容入口）。"""
    owner = owner or "local"
    task = str(task or "")
    crisis = bool(crisis_level)
    out = {
        "crisis": crisis,
        "crisis_level": str(crisis_level or ""),
        "privacy": False,
        "quiet": False,
        "cold": False,
        "tired": False,
        "boundary_level": 0,
        "states": [],
        "suppressed": [],      # 只有原因码，不含原文
        "text": "",
        "hints": {"privacy": "", "quiet": ""},
    }
    suppressed = out["suppressed"]

    # 1) 他的请求：没想讲的私事 / 想安静（高于她的状态与表达建议）
    privacy_hint = ""
    try:
        import privacy_space as _ps

        _ps.note(owner, task)
        privacy_hint = _ps.hint(owner) or ""
    except Exception:
        privacy_hint = ""
    privacy = bool(privacy_hint)
    quiet = wants_quiet(task)
    out["privacy"] = privacy
    out["quiet"] = quiet
    if crisis:
        if privacy:
            suppressed.append("privacy_hint:crisis")
        if quiet:
            suppressed.append("quiet_hint:crisis")
    else:
        out["hints"]["privacy"] = privacy_hint
        if privacy:
            _record(record, {"event": "privacy_hint"})
        if quiet:
            out["hints"]["quiet"] = (
                "\n\n【他想静静】他说想安静 / 暂时不想说：应一声短的就好"
                "（不追问原因，不解释自己会怎么陪，也别连着安抚）。"
                "他重新开口、换话题时，跟着他的新话题走。\n"
            )
            _record(record, {"event": "quiet_ask"})

    # 2) 她的余冷 / 倦（读，不在这里推进余冷；tick 由 react 开头做一次）
    cold = False
    try:
        import cold_mood as _cm

        cold = bool(_cm.get(owner))
    except Exception:
        cold = False
    out["cold"] = cold

    parts: list[str] = []
    mood = "cold" if cold else ""
    if not crisis:
        try:
            import tired as _td

            # 先判再推进：否则第 3 次进来 turns 已是 3，active() 直接清掉 → 只给 2 轮
            _tb = _td.block(owner)
            _td.tick(owner)
            if _tb:
                parts.append(_tb)
                mood = "tired"
                out["tired"] = True
                suppressed.append("shape:tired")
        except Exception:
            pass
        if cold:
            suppressed.append("shape:cold")
        if mood in ("cold", "tired"):
            suppressed.append("proud:" + mood)

        allow_style = not (privacy or quiet)
        if not allow_style:
            why = "privacy" if privacy else "quiet"
            for _k in ("shape", "soft_ok", "proud"):
                suppressed.append(f"{_k}:{why}")

        # 形状：冷/倦时不给（她那会儿不需要额外规矩）；他的隐私/安静请求也压过它
        if allow_style and not mood and len(parts) < 2:
            try:
                import shape as _sh

                _sb = _sh.block(session_id)
                if _sb:
                    parts.append(_sb)
                    _record(record, {"event": "style_suggestion", "kind": "shape"})
            except Exception:
                pass
        # 轻拒绝许可：仍受"他的请求"限制；冷的时候保留（与冷的方向一致）
        if allow_style and len(parts) < 2:
            try:
                import soft_ok as _so

                _s2 = _so.block(session_id)
                if _s2:
                    parts.append(_s2)
                    _record(record, {"event": "style_suggestion", "kind": "soft_ok"})
            except Exception:
                pass
        # 小得意：每轮都走一格（不然冷却数的是"被夸次数"），但冷/倦时不给
        try:
            import proud as _pr

            _pr.tick(session_id)
            if allow_style and mood not in ("cold", "tired") and len(parts) < 2:
                _p2 = _pr.block(session_id, task, mood=mood)
                if _p2:
                    parts.append(_p2)
                    _record(record, {"event": "style_suggestion", "kind": "proud"})
        except Exception:
            pass
    else:
        # 危机轮次像原来一样：不推进 tired/proud，也不给任何表达建议
        for _k in ("shape", "soft_ok", "proud", "tired"):
            suppressed.append(f"{_k}:crisis")

    out["text"] = "".join(parts[:2])

    # 3) 边界只做只读信息，不进提示（边界提示仍由 context_builder 生成）
    try:
        import boundary as _bnd

        out["boundary_level"] = int(_bnd.level(owner) or 0)
    except Exception:
        pass

    states: list[str] = []
    if crisis:
        states.append("crisis")
    if privacy:
        states.append("privacy")
    if quiet:
        states.append("quiet")
    if cold:
        states.append("cold")
    if out["tired"]:
        states.append("tired")
    out["states"] = states
    _record(
        record,
        {
            "event": "state_arbitration",
            "active": list(states),
            "suppressed": list(suppressed),
            "boundary": out["boundary_level"],
            "crisis": out["crisis_level"],
        },
    )
    return out
