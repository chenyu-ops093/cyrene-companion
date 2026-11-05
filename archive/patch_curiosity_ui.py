"""侧栏「她想给你看的」加上：今日用量 + 每天分享几篇可调（幂等）。"""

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
APP = BASE / "app.py"


def main() -> int:
    t = APP.read_text(encoding="utf-8")
    if "每天最多分享" in t:
        print("   已经改过，跳过")
        return 0

    old = '''            _items = _cur.items()
            _pend = [x for x in _items if not x.get("read")]
            st.caption(f"共 {len(_items)} 篇 · 你还没看 {len(_pend)} 篇")'''
    new = '''            _st = _cur.state()
            _item_list = _cur.items()
            _pend = [x for x in _item_list if not x.get("read")]
            st.caption(
                f"今天读了 {_st.get('reads', 0)}/{_st.get('read_limit', 6)} 页 · "
                f"分享了 {_st.get('shared', 0)}/{_st.get('share_limit', 3)} 篇 · "
                f"你还没看 {len(_pend)} 篇"
            )

            _share_now = int(_st.get("share_limit", 3))
            _share_new = st.slider("每天最多分享几篇", 1, 6, _share_now, key="cur_share_limit",
                                   help="想让她多分享就调大；每多 1 篇约多花 4300 token（≈1 句聊天）")
            if _share_new != _share_now:
                _st["share_limit"] = int(_share_new)
                Path(config.BASE_DIR / "curiosity_state.json").write_text(
                    __import__("json").dumps(_st, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                st.rerun()

            _items = _item_list'''
    assert old in t, "面板锚点没找到"
    t = t.replace(old, new, 1)
    APP.write_text(t, encoding="utf-8")
    print("   已加今日用量 + 滑块")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
