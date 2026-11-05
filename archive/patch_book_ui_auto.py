"""把自动读书接到托盘 + 面板加开关/共读按钮（幂等）。"""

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
APP = BASE / "app.py"

TRAY_LOOP = '''
    # ---- 她每晚读一章（21:00 之后，一天一次） ----
    def books_loop() -> None:
        try:
            import bookshelf
        except Exception as exc:
            log(f"读书循环不可用（跳过）：{exc}")
            return
        while True:
            time.sleep(600)
            try:
                result = bookshelf.auto_read_tick(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("ok"):
                    log(f"她今晚读了：《{result.get('book')}》{result.get('chapter')}（{result.get('progress')}）")
            except Exception as exc:
                log(f"读书循环异常（忽略）：{exc}")

    threading.Thread(target=books_loop, daemon=True).start()
'''

APP_TOGGLE = '''            _cfg = _bs.auto_settings()
            _auto = st.toggle(
                "她每晚自动读一章",
                value=bool(_cfg.get("enabled", True)),
                key="book_auto_enabled",
                help="到点自己读一章（默认 21:00），读完会通知你",
            )
            if _auto != bool(_cfg.get("enabled", True)):
                _bs.set_auto(enabled=_auto)
                st.rerun()

'''

APP_COREAD = '''                if _c2.button("我读完了", key=f"coread_{_b.get('id')}"):
                    with st.spinner("她在想问题…"):
                        _q = _bs.mark_user_read(str(_b.get("id")))
                    if _q.get("ok"):
                        st.session_state["_last_book_note"] = (
                            "【共读讨论 · " + (_q.get("chapter") or "") + "】\\n"
                            + "\\n".join("- " + x for x in (_q.get("questions") or []))
                        )
                        st.rerun()
                    else:
                        st.warning(_q.get("error") or "出不了题")

'''


def patch_tray() -> None:
    t = TRAY.read_text(encoding="utf-8")
    if "books_loop" in t:
        print("   tray: 已接好")
        return
    anchor = '''    log("托盘已就绪")'''
    assert anchor in t, "找不到托盘就绪"
    t = t.replace(anchor, TRAY_LOOP.strip("\n") + "\n\n" + anchor, 1)
    TRAY.write_text(t, encoding="utf-8")
    print("   tray: 已加每晚读书循环")


def patch_app() -> None:
    t = APP.read_text(encoding="utf-8")
    if "book_auto_enabled" in t:
        print("   app: 已接好")
        return
    # 1) 自动开关：放在"给她一本新书"之前
    old = '''            _up = st.file_uploader('''
    assert old in t, "找不到上传控件"
    t = t.replace(old, APP_TOGGLE + old, 1)

    # 2) 共读按钮：放在"读后感"按钮之前
    old2 = '''                    if _c2.button("读后感", key=f"reviewbook_{_b.get('id')}"):'''
    assert old2 in t, "找不到读后感按钮"
    t = t.replace(old2, APP_COREAD + old2, 1)

    APP.write_text(t, encoding="utf-8")
    print("   app: 已加自动开关 + 共读按钮")


if __name__ == "__main__":
    patch_tray()
    patch_app()
