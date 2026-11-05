"""给 QQ 桥接加"群聊模式"：只在被 @ 时回，群成员一律按访客对待（不提伙伴）。

设计
    · 群要白名单（group_ids），不在名单里的群一律不理
    · 只有消息里 @ 了她才回（group_at_only=True）
    · 群里每个人单独一个会话（qq_g<群号>_<QQ号>），owner=qq:<QQ号> → 走访客模式
    · 群里不带工具、回复更短
"""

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

DEFAULTS_OLD = '''    "owner_uins": [],'''
DEFAULTS_NEW = '''    "owner_uins": [],
    "group_ids": [],
    "group_at_only": True,
    "group_max_chars": 120,'''

SEND_GROUP = '''

def send_group(gid: str, text: str, at_uin: str | None = None, conf: dict | None = None) -> bool:
    """发到群里；给了 at_uin 就先 @ 那个人。"""
    conf = conf or cfg()
    text = _strip_codes((text or "").strip())
    if not text:
        return False
    limit = int(conf.get("group_max_chars") or 120)
    if len(text) > limit:
        text = text[:limit].rstrip("，。、 ") + "…"
    parts = []
    if at_uin:
        parts.append({"type": "at", "data": {"qq": str(at_uin)}})
        parts.append({"type": "text", "data": {"text": " "}})
    parts.append({"type": "text", "data": {"text": text}})
    try:
        _api("/send_group_msg", {"group_id": int(gid), "message": parts}, conf)
        return True
    except Exception as exc:
        _log.warning("QQ 群发送失败：%s", exc)
        return False


def _group_session_id(gid: str, uin: str) -> str:
    return f"qq_g{gid}_{uin}"
'''

REPLY_OLD = '''def reply_for(uin: str, text: str, image: bytes | None = None) -> str:
    """调她的主体，拿到回复；同时把两边消息存进会话库（保持连续记忆）。"""
    sid = _session_id(uin)'''
REPLY_NEW = '''def reply_for(
    uin: str,
    text: str,
    image: bytes | None = None,
    owner: str | None = None,
    sid: str | None = None,
) -> str:
    """调她的主体，拿到回复；同时把两边消息存进会话库（保持连续记忆）。

    群聊时传入 owner=f"qq:<QQ>" 与 sid=群会话，她会按"访客"对待对方（不提伙伴）。
    """
    sid = sid or _session_id(uin)
    owner = owner or "local"'''

REACT_OLD = '''    result = react(text or "（我发了一张图片）", history=history, session_id=sid, owner="local", image=image)'''
REACT_NEW = '''    result = react(text or "（我发了一张图片）", history=history, session_id=sid, owner=owner, image=image)'''

POLL_OLD = '''    allow = [str(x) for x in (conf.get("owner_uins") or [])]
    if not allow:
        _log.info("QQ：白名单为空，先不回（候选发送者：%s）", ", ".join(p for _, p in cands[:3]))
        return

    for _, peer in cands:'''
POLL_NEW = '''    allow = [str(x) for x in (conf.get("owner_uins") or [])]
    if not allow:
        _log.info("QQ：白名单为空，先不回（候选发送者：%s）", ", ".join(p for _, p in cands[:3]))
        return

    # ---------- 群聊（只在被 @ 时回） ----------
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

    for _, peer in cands:'''


def main() -> int:
    t = BRIDGE.read_text(encoding="utf-8")
    changed = []

    def sub(old: str, new: str, label: str) -> None:
        nonlocal t
        if new.split("\n")[0].strip() and new.strip()[:40] in t and label != "defaults":
            print(f"   {label}: 似乎已改过")
            return
        if old not in t:
            print(f"   {label}: 找不到锚点")
            return
        t = t.replace(old, new, 1)
        changed.append(label)

    sub(DEFAULTS_OLD, DEFAULTS_NEW, "defaults")
    if "def send_group(" not in t:
        anchor = "def reply_for("
        t = t.replace(anchor, SEND_GROUP.strip("\n") + "\n\n\n" + anchor, 1)
        changed.append("send_group")
    sub(REPLY_OLD, REPLY_NEW, "reply_for 签名")
    sub(REACT_OLD, REACT_NEW, "react owner")
    sub(POLL_OLD, POLL_NEW, "poll 群聊")

    BRIDGE.write_text(t, encoding="utf-8")
    print("   改了:", "、".join(changed) or "（无）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
