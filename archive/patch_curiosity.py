"""把 curiosity（她自己逛）接进托盘循环、提示词、侧栏（幂等）。"""

from __future__ import annotations

# ===== 目录调整补丁（2026-11 整理）：本文件原在项目根，现移入子目录 =====
# 作用：找到项目根（有 config.py 的那一层），保证 import 本地模块、以及所有
# "相对项目根"的路径照样能用。跟本文件在几层目录里无关——别再改成写死的 parents[N]。
import sys as _sys, pathlib as _pathlib
_p = _pathlib.Path(__file__).resolve().parent
while _p != _p.parent and not (_p / "config.py").exists():
    _p = _p.parent
_ROOT = _p
if str(_ROOT) not in _sys.path:
    _sys.path.insert(0, str(_ROOT))
del _sys, _pathlib, _p
# ===== 补丁结束 =====

from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
TRAY = BASE / "launcher" / "tray.pyw"
CTX = BASE / "context_builder.py"
APP = BASE / "app.py"


def patch_tray() -> None:
    t = TRAY.read_text(encoding="utf-8")
    if "curiosity" in t:
        print("   tray: 已接好")
        return
    anchor = "def care_loop():"
    add = '''def curiosity_loop():
    """她自己去逛：每天最多 2 篇，只在 10:00~22:00 之间试。"""
    import time as _time

    while True:
        try:
            hour = _time.localtime().tm_hour
            if 10 <= hour <= 22:
                import curiosity

                if curiosity.pending() or True:
                    result = curiosity.explore(
                        notify=lambda msg: icon.notify(msg, "昔涟")
                    )
                    if result.get("ok"):
                        print("[curiosity] 分享了:", (result.get("item") or {}).get("title"), flush=True)
        except Exception as exc:
            print("[curiosity] 出错:", exc, flush=True)
        _time.sleep(3600)


''' + anchor
    assert anchor in t, "找不到 care_loop"
    t = t.replace(anchor, add, 1)

    # 启动时把线程也拉起来（紧跟在 care 线程之后）
    old_start = "threading.Thread(target=care_loop, daemon=True).start()"
    new_start = old_start + "\n    threading.Thread(target=curiosity_loop, daemon=True).start()"
    assert old_start in t, "找不到 care 线程启动行"
    t = t.replace(old_start, new_start, 1)

    TRAY.write_text(t, encoding="utf-8")
    print("   tray: 已加 curiosity_loop")


def patch_ctx() -> None:
    t = CTX.read_text(encoding="utf-8")
    if "her_finds" in t:
        print("   context_builder: 已接好")
        return

    old = '''        # 她的取舍原则：6 条核心常驻（稳定前缀），其余靠检索（易变区）'''
    new = '''        # 她自己逛到、还没跟你提过的文章
        finds_block = ""
        try:
            import curiosity as _cur

            _hint = _cur.next_hint()
            if _hint:
                finds_block = "\\n<her_finds>\\n" + _hint + "\\n</her_finds>\\n"
        except Exception:
            finds_block = ""

''' + old
    assert old in t, "找不到核心原则锚点"
    t = t.replace(old, new, 1)

    old_join = 'f"{core_rules}\\n{facts_block}'
    new_join = 'f"{core_rules}\\n{finds_block}\\n{facts_block}'
    assert old_join in t, "找不到拼接锚点"
    t = t.replace(old_join, new_join, 1)

    CTX.write_text(t, encoding="utf-8")
    print("   context_builder: 已注入 <her_finds>")


def patch_app() -> None:
    t = APP.read_text(encoding="utf-8")
    if "她想给你看的" in t:
        print("   app: 已接好")
        return

    anchor = "    # ---------------- 她读过的 ----------------"
    add = '''    # ---------------- 她想给你看的 ----------------
    with st.expander("💡 她想给你看的"):
        try:
            import curiosity as _cur

            _enabled = bool(_cur.state().get("enabled", True))
            _new = st.toggle("让她自己去逛", value=_enabled, key="cur_enabled",
                             help="她每天最多找 2 篇自己感兴趣的文章分享给你")
            if _new != _enabled:
                _cur.set_enabled(_new)
                st.rerun()

            _items = _cur.items()
            _pend = [x for x in _items if not x.get("read")]
            st.caption(f"共 {len(_items)} 篇 · 你还没看 {len(_pend)} 篇")
            if st.button("🔄 现在让她逛一次", key="btn_cur_run", **wide()):
                with st.spinner("她去逛了…"):
                    _r = _cur.explore(force=True)
                if _r.get("ok"):
                    st.success("她找到了一篇，下面是她的推荐")
                    st.rerun()
                else:
                    st.info(f"这次没找到合适的（{_r.get('skipped')}）")

            for _it in reversed(_items[-12:]):
                _c1, _c2 = st.columns([6, 1])
                _mark = "" if _it.get("read") else "🆕 "
                _c1.markdown(f"{_mark}**{_it.get('title','')[:50]}**")
                _c1.caption(f"{_it.get('message','')[:100]}")
                _c1.caption(f"[原文]({_it.get('url','')}) · {_it.get('host','')} · {_it.get('at','')}")
                if _c2.button("✓", key=f"seen_{_it.get('id')}", help="标记已读"):
                    _cur.mark_seen(_it.get("id") or "")
                    st.rerun()
        except Exception as _exc:
            st.caption(f"读取失败：{_exc}")

''' + anchor
    assert anchor in t, "找不到她读过的锚点"
    t = t.replace(anchor, add, 1)
    APP.write_text(t, encoding="utf-8")
    print("   app: 已加「她想给你看的」面板")


if __name__ == "__main__":
    patch_tray()
    patch_ctx()
    patch_app()
