"""侧栏里的小页面：她的日记、年表。

2026-11 从 app.py 搬出来；行为逐字未改。
"""
from __future__ import annotations

import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
if str(_p) not in _sys.path:
    _sys.path.insert(0, str(_p))
del _sys, _pathlib, _p

import streamlit as st
from st_compat import wide


def _goto(view: str) -> None:
    """切换页面：排一个意图，重跑时在控件创建前应用。"""
    st.session_state["_goto"] = view
    st.rerun()


def _render_diary_page() -> None:
    """她的日记：单独一页（不进侧边栏，避免打扰观感）。"""
    try:
        import diary as diary_mod
    except Exception as exc:
        st.error(f"日记模块加载失败：{exc}")
        return

    entries = diary_mod.entries("local", limit=40)
    head_left, head_right = st.columns([3, 2])
    with head_left:
        st.markdown("### 📔 她的日记")
        st.caption(f"共 {len(entries)} 篇 · 周记每周一篇，其余只写给值得留下的那些天")
    with head_right:
        col_a, col_b = st.columns(2)
        if col_a.button("让她写一篇", key="btn_diary_write", **wide()):
            with st.spinner("她正在落笔…"):
                result = diary_mod.write("local", "daily", diary_mod.today())
            if result.get("ok"):
                st.success(f"写好了：{result.get('title')}")
                st.rerun()
            else:
                st.error(result.get("error") or "这一次没写成")
        if col_b.button("写周记", key="btn_diary_weekly", **wide()):
            with st.spinner("她正在回顾这一周…"):
                result = diary_mod.write("local", "weekly", diary_mod.today())
            if result.get("ok"):
                st.success(f"写好了：{result.get('title')}")
                st.rerun()
            else:
                st.error(result.get("error") or "这一次没写成")

    st.markdown("")

    if not entries:
        st.info(
            "她还没写过日记。\n\n"
            "自动规矩：每周一篇周记；某天有纪念日、种了心情花、或你们聊得比较多，就会给她写一篇「那一天」。"
            "也可以点上面的按钮让她现在就写。"
        )
        return

    for entry in entries:
        tag = "周记" if entry.get("kind") == "weekly" else "日记"
        with st.container(border=True):
            top_left, top_right = st.columns([6, 1])
            top_left.markdown(f"**{entry.get('title') or '无题'}**　`{entry.get('day')} · {tag}`")
            if top_right.button("✕", key=f"del_diary_{entry.get('id')}", help="删掉这一篇"):
                diary_mod.remove("local", int(entry.get("id")))
                st.rerun()
            st.markdown(entry.get("body") or "")


def _render_timeline_page() -> None:
    """我们的年表：日记 / 里程碑 / 她记得的事，按时间倒序串起来。"""
    try:
        import timeline as tl
    except Exception as exc:
        st.error(f"年表模块加载失败：{exc}")
        return

    _kind_options = {"日记": ("daily", "weekly"), "纪念日": ("milestone",), "她记得的事": ("fact",)}
    head_left, head_right = st.columns([3, 2])
    with head_left:
        st.markdown("### 🌱 我们的年表")
    with head_right:
        _range_label = st.selectbox(
            "时间范围", ["全部", "最近 7 天", "最近 30 天", "最近 90 天"], key="tl_range", label_visibility="collapsed"
        )
    _days = {"全部": None, "最近 7 天": 7, "最近 30 天": 30, "最近 90 天": 90}[_range_label]

    _picked_kinds = st.multiselect(
        "显示哪些",
        list(_kind_options.keys()),
        default=list(_kind_options.keys()),
        key="tl_kinds",
        label_visibility="collapsed",
    )
    if not _picked_kinds:
        st.info("至少选一类，才能看到年表哦。")
        return

    _kinds: list[str] = []
    for label in _picked_kinds:
        _kinds.extend(_kind_options[label])

    events = tl.collect(
        "local",
        include_diary=any(k in _kinds for k in ("daily", "weekly")),
        include_facts="fact" in _kinds,
        include_milestones="milestone" in _kinds,
    )
    events = tl.in_range(events, _days)

    if not events:
        st.info("这段时间还没有记忆。等你们多聊几天，她会慢慢把它填满的。")
        return

    stats = tl.stats(events)
    kind_bits = " · ".join(f"{tl.KIND_LABELS.get(k, k)} {v}" for k, v in sorted(stats["kinds"].items()))
    st.caption(
        f"从 **{stats['first']}** 到 **{stats['last']}**，跨 {stats['span_days']} 天 · 共 {stats['count']} 条（{kind_bits}）"
    )

    for month, month_items in tl.group_by_month(events):
        st.markdown(f"#### {tl.month_label(month)}")
        for day, day_items in tl.group_by_day(month_items):
            with st.container(border=True):
                st.markdown(
                    f"`{tl.day_label(day)}`　<span style='opacity:.55;font-size:.85em'>{tl.relative(day)}</span>",
                    unsafe_allow_html=True,
                )
                for event in day_items:
                    if event.kind in ("daily", "weekly"):
                        with st.expander(f"{event.icon} {event.label} · {event.title}", expanded=False):
                            st.markdown(event.detail or "（这一篇没有正文）")
                    elif event.kind == "fact":
                        st.markdown(f"{event.icon} **{event.title}**：{event.detail}")
                    else:
                        st.markdown(f"{event.icon} **{event.title}**　<span style='opacity:.6;font-size:.85em'>{event.detail}</span>", unsafe_allow_html=True)


