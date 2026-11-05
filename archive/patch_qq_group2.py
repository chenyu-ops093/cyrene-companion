"""补上群聊的两处：react 的 owner 参数、轮询里的群分支。"""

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

BRIDGE = Path(__file__).resolve().parents[1] / "qq_bridge.py"

OLD_REACT = '    result = react(text or "（我发了一张图片）", history=history, session_id=sid, owner="local", image=image)'
NEW_REACT = '    result = react(text or "（我发了一张图片）", history=history, session_id=sid, owner=owner, image=image)'

GROUP_BLOCK = '''    # ---------- 群聊：只在被 @ 时回；群成员一律按访客对待 ----------
    groups = [str(x) for x in (conf.get("group_ids") or [])]
    if groups:
        at_only = bool(conf.get("group_at_only", True))
        for c in contacts:
            if c.get("chatType") != 2:
                continue
            gid = str(c.get("peerUin") or "")
            if gid not in groups:
                continue
            try:
                gh = _api("/get_group_msg_history", {"group_id": int(gid), "count": 10}, conf)
            except Exception:
                continue
            for msg in ((gh.get("data") or {}).get("messages") or []):
                mid = str(msg.get("message_id") or "")
                if not mid or mid in seen_new:
                    continue
                seen_new.add(mid)
                sender = str((msg.get("sender") or {}).get("user_id") or "")
                if not sender or sender == str(self_id):
                    continue
                raw = str(msg.get("raw_message") or "")
                if at_only and f"[CQ:at,qq={self_id}]" not in raw:
                    continue
                text = _clean_text(_cq_face_text(raw))
                if not text:
                    continue
                _log.info("QQ 群（%s/%s）：%s", gid, sender, text[:40])
                try:
                    answer = reply_for(
                        sender,
                        text,
                        None,
                        owner=f"qq:{sender}",
                        sid=_group_session_id(gid, sender),
                    )
                except Exception as exc:
                    _log.warning("QQ 群回复失败：%s", exc)
                    answer = "人家这边有点小状况，等下再说呀"
                send_group(gid, answer, at_uin=sender, conf=conf)

'''


def main() -> int:
    t = BRIDGE.read_text(encoding="utf-8")
    if OLD_REACT in t:
        t = t.replace(OLD_REACT, NEW_REACT, 1)
        print("   react: owner 已参数化")
    elif NEW_REACT in t:
        print("   react: 已经是参数化")
    else:
        print("   react: 找不到")

    anchor = "    for _, peer in cands:"
    if "群聊：只在被 @ 时回" in t:
        print("   poll: 已有群分支")
    elif anchor in t:
        t = t.replace(anchor, GROUP_BLOCK + anchor, 1)
        print("   poll: 已插入群分支")
    else:
        print("   poll: 找不到 for 循环")

    BRIDGE.write_text(t, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
