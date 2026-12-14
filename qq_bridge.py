"""QQ 桥：让昔涟在 QQ 上和你聊天（NapCat / OneBot v11 反向 HTTP）。

结构
    NapCat（登录你的 QQ） --事件 POST--> 本服务 :8790/qq
       └─ 过滤：只回你（白名单 UIN）
       └─ 取历史 → 调 react() → 把回复 POST 回 NapCat /send_private_msg

跑法
    python qq_bridge.py            # 前台
    pythonw launcher/start_qq_bridge.pyw   # 后台（托盘/开机时可以拉）

配置
    qq_bridge.json
      { "api": "http://127.0.0.1:3000", "token": "", "owner_uins": [123456789],
        "port": 8790, "self_name": "昔涟" }
"""

from __future__ import annotations
import json_store

import json
import re
import time
import uuid
from pathlib import Path

import requests
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import config
import session_store
from simple_agent.agent import react

BASE = Path(__file__).resolve().parent
CFG_FILE = BASE / "qq_bridge.json"
DEFAULT = {
    "api": "http://127.0.0.1:3000",
    "token": "",
    "owner_uins": [],
    "group_ids": [],
    "group_at_only": True,
    "group_reply_by_name": True,
    "group_recognize_owner": True,
    "group_rate_per_min": 3,
    "group_max_chars": 160,
    "port": 8790,
    "self_name": "昔涟",
    "enabled": True,
}

app = FastAPI()
_log = config.get_logger()


def cfg() -> dict:
    data = dict(DEFAULT)
    try:
        if CFG_FILE.is_file():
            data.update(json.loads(CFG_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    return data


def save_cfg(data: dict) -> None:
    out = dict(DEFAULT)
    out.update(data)
    json_store.save(CFG_FILE, out)


def _session_id(uin: str) -> str:
    return f"qq_{uin}"


def _clean_text(raw: str) -> str:
    """去掉 CQ 码，只留纯文本。"""
    text = re.sub(r"\[CQ:[^\]]+\]", "", raw or "")
    return re.sub(r"\s+", " ", text).strip()


def _image_urls(raw: str) -> list[str]:
    return re.findall(r"\[CQ:image,[^\]]*?url=([^,\]]+)", raw or "")


def _api(url: str, payload: dict, conf: dict) -> dict:
    headers = {"Content-Type": "application/json"}
    if conf.get("token"):
        headers["Authorization"] = f"Bearer {conf['token']}"
    resp = requests.post(f"{conf['api'].rstrip('/')}{url}", json=payload, headers=headers, timeout=20)
    resp.raise_for_status()
    return resp.json() if resp.content else {}


def _strip_codes(text: str) -> str:
    """去掉 [happy] 这种表情代码和多余空行。"""
    text = re.sub(r"\[[a-zA-Z_]{2,20}\]", "", text or "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def send_private(uin: str, text: str, conf: dict | None = None) -> bool:
    conf = conf or cfg()
    text = _strip_codes((text or "").strip())
    if not text:
        return False
    # QQ 单条消息别太长，按 800 字切
    parts = [text[i : i + 800] for i in range(0, len(text), 800)]
    ok = True
    for part in parts:
        try:
            _api("/send_private_msg", {"user_id": int(uin), "message": part, "auto_escape": True}, conf)
        except Exception as exc:
            _log.warning("QQ 发送失败：%s", exc)
            ok = False
    return ok


# ---------- 群聊旁听（不@也读，@才说）----------
HEARD_DIR = config.BASE_DIR / "data" / "group_heard"
_HEARD_MAX = 40


def _heard_path(gid: str):
    return HEARD_DIR / f"{gid}.json"


def remember_group(gid: str, name: str, text: str) -> None:
    """记下群里的一句话（不管是不是对她说的）。"""
    try:
        HEARD_DIR.mkdir(parents=True, exist_ok=True)
        path = _heard_path(gid)
        items = []
        if path.is_file():
            items = json.loads(path.read_text(encoding="utf-8"))
        items = (items or [])[-_HEARD_MAX:]
        items.append({"n": str(name)[:12], "t": str(text)[:80]})
        json_store.save(path, items)
    except Exception:
        pass


def heard_lines(gid: str, limit: int = 20) -> list[str]:
    try:
        path = _heard_path(gid)
        if not path.is_file():
            return []
        items = json.loads(path.read_text(encoding="utf-8")) or []
        return [f"{i.get('n')}：{i.get('t')}" for i in items[-limit:]]
    except Exception:
        return []


def _group_context(msgs: list, self_id: str, limit: int = 6) -> str:
    """把群历史拼成"谁说了什么"，给她当上下文。"""
    lines: list[str] = []
    for m in (msgs or [])[-limit:]:
        if not isinstance(m, dict):
            continue
        snd = m.get("sender") or {}
        uid = str(snd.get("user_id") or "")
        if uid == str(self_id):
            continue
        name = str(snd.get("card") or snd.get("nickname") or uid)[:12]
        txt = _clean_text(_cq_face_text(_msg_text(m)))
        if not txt:
            continue
        lines.append(f"{name}：{txt[:60]}")
    if not lines:
        return ""
    return "【群里刚才在聊】（这是群聊，你只看到最近几条，不知道全部前因）\n" + "\n".join(lines)


# 群里绝对不能出现的私事标记（出口兜底：真说漏了就换掉整句）
_GROUP_PRIVATE = (
    "只有我们", "私下", "上次我们", "我们俩", "表白", "约定", "玫瑰", "日记",
    "绰号", "你答应的", "你跟我说过", "偷偷", "只有你知道",
)


def _group_public_safe(text: str) -> str:
    s = str(text or "")
    if any(w in s for w in _GROUP_PRIVATE):
        return "这个不太好当众讲呀，私下再说吧。"
    return s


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
        _log.info("QQ 群发送(group=%s, at=%s)：%s", gid, at_uin or "无", str(text)[:40])
        _api("/send_group_msg", {"group_id": int(gid), "message": parts}, conf)
        return True
    except Exception as exc:
        _log.warning("QQ 群发送失败：%s", exc)
        return False


_HER_NAMES = ("小 cyrene", "小cyrene", "昔涟", "昔莲", "cyrene", "Cyrene", "093", "小涟", "希涟")
_GROUP_HITS: dict[str, list[float]] = {}


def _group_rate_ok(gid: str, per_min: int = 3) -> bool:
    """每个群每分钟最多 per_min 条。"""
    import time as _t

    now = _t.time()
    hits = [x for x in _GROUP_HITS.get(gid, []) if now - x < 60]
    if len(hits) >= max(1, per_min):
        _GROUP_HITS[gid] = hits
        return False
    hits.append(now)
    _GROUP_HITS[gid] = hits
    return True


def _group_session_id(gid: str, uin: str) -> str:
    return f"qq_g{gid}_{uin}"


def reply_for(
    uin: str,
    text: str,
    image: bytes | None = None,
    owner: str | None = None,
    sid: str | None = None,
    context: str = "",
) -> str:
    """调她的主体，拿到回复；同时把两边消息存进会话库（保持连续记忆）。

    群聊时传入 owner=f"qq:<QQ>" 与 sid=群会话，她会按"访客"对待对方（不提伙伴）。
    """
    sid = sid or _session_id(uin)
    owner = owner or "local"
    store = session_store.store

    rows = store.get_messages(sid, limit=12)
    history = [{"role": r.get("role"), "content": r.get("content")} for r in rows if r.get("content")]

    # 图片：把"看见的东西"变成一句话（OCR + 形状；配了视觉模型就优先用它）
    _img_note = ""
    if image:
        try:
            import see_image as _si

            _img_note = _si.note(image)
        except Exception as _exc:
            _img_note = "（他发来一张图，没看清是什么——可以问他一句。）"
            _log.warning("QQ 看图失败：%s", _exc)

    store.add_message(sid, "user", (text or "") + ((" " + _img_note) if _img_note else "") or "（图片）",
                      client_id=f"qq-{uuid.uuid4().hex[:10]}")
    _task = text or "（我发了一张图片）"
    if _img_note:
        _task = _task + "\n" + _img_note
    # 同一句连着发（第 2 次起）：别一条条数着回，也别越回越长
    try:
        _rep = _repeat_info(sid, (text or "").strip())
        if _rep >= 2:
            _task = _task + (
                "\n\n【他在连着发同一句】别去数次数（不说「第几回」），也别越回越长："
                "一句短的就行，像被逗笑或者拿他没办法那样应一下；没什么新话可说，就只应半句。"
            )
    except Exception:
        pass
    try:
        from datetime import datetime as _dt2

        _task = f"【现在 {_dt2.now().strftime('%H:%M')}】" + _task
    except Exception:
        pass
    if context:
        # 用固定标记隔开：她的"判定器"只看前面那句真正对她说的话
        _task = _task + "\n\n【群里最近的消息（只供参考，不要直接复述）】\n" + context
    result = react(_task, history=history, session_id=sid, owner=owner)
    stream = result.get("answer_stream")
    answer = ""
    try:
        answer = "".join(str(x) for x in stream) if stream is not None else ""
    except Exception:
        answer = str(stream or "")
    answer = answer.strip()
    # 危机硬拦截：拆成两条慢慢发（一口气五条像系统告警，不像人）
    if result.get("status") == "crisis" and "\\n\\n" in answer:
        _parts = [x.strip() for x in answer.split("\\n\\n") if x.strip()]
        for _i, _p in enumerate(_parts):
            if _i:
                time.sleep(1.2)
            send_private(peer, _p, conf)
        return answer

    if not answer:
        err = result.get("error") or result.get("status") or "空回复"
        _log.warning("QQ：回复为空（%s）", str(err)[:120])
        answer = "人家刚才走神了…你能再说一遍吗？"
    store.add_message(sid, "assistant", answer, client_id=f"qq-{uuid.uuid4().hex[:10]}")

    # 客人留下的一句话（只留句子，不记是谁；上限在 guest_gift 里）
    try:
        import guest_gift as _gg

        _gg.maybe_store(owner, text or "")
    except Exception:
        pass

    # 也进长期记忆（按 owner 隔离：你的是你的，别人的是别人的）
    try:
        import memory_rag as _mr

        _rag = getattr(_mr, "rag", None) or _mr.MemoryRAG()
        _rag.add_memory(text or "（图片）", answer, session_id=sid, owner=owner or "local")
    except Exception as _exc:
        _log.warning("QQ 写记忆失败：%s", _exc)
    return answer


# ---------------- 图片 / 表情 ----------------
def _cq_face_text(text: str) -> str:
    """把 [CQ:face,id=14] / [CQ:mface] 变成人能懂的说法。"""
    text = re.sub(r"\[CQ:face,[^\]]*\]", "（发了个QQ表情）", text or "")
    text = re.sub(r"\[CQ:mface[^\]]*\]", "（发了个表情包）", text or "")
    text = re.sub(r"\[CQ:bface[^\]]*\]", "（发了个表情）", text or "")
    return text


def _to_data_url(raw: bytes) -> str:
    """图片字节 → data URL；动图取第一帧。"""
    import base64
    import io

    if not raw:
        return ""
    try:
        from PIL import Image, ImageSequence

        img = Image.open(io.BytesIO(raw))
        # 动态图取第一帧
        try:
            it = ImageSequence.Iterator(img)
            img = next(it)
        except Exception:
            pass
        img = img.convert("RGB")
        # 太大就缩到长边 1024，省 token
        try:
            img.thumbnail((1024, 1024))
        except Exception:
            pass
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        # PIL 打不开就按原始字节猜类型
        try:
            if raw[:3] == b"\xff\xd8\xff":
                mime = "image/jpeg"
            elif raw[:8] == b"\x89PNG\r\n\x1a\n":
                mime = "image/png"
            elif raw[:4] == b"GIF8":
                return ""      # 动图没法直接给，放弃了
            else:
                mime = "image/jpeg"
            b64 = base64.b64encode(raw).decode("ascii")
            return f"data:{mime};base64,{b64}"
        except Exception:
            return ""


def _image_from_message(raw_message, message_array) -> str:
    """从 CQ 码或 message 数组里找出第一张图的 URL。"""
    urls = re.findall(r"\[CQ:image,[^\]]*?url=([^,\]]+)", str(raw_message or ""))
    if not urls and isinstance(message_array, list):
        for seg in message_array:
            if not isinstance(seg, dict):
                continue
            if seg.get("type") == "image":
                data = seg.get("data") or {}
                u = data.get("url") or data.get("file") or ""
                if u.startswith("http"):
                    urls.append(u)
    return urls[0] if urls else ""


def _download_data_url(url: str) -> str:
    if not url:
        return ""
    try:
        raw = requests.get(url, timeout=25).content
    except Exception:
        return ""
    return _to_data_url(raw)


@app.post("/qq")
async def on_event(request: Request):
    conf = cfg()
    if not conf.get("enabled", True):
        return JSONResponse({"ok": True, "skipped": "disabled"})

    try:
        event = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "bad json"}, status_code=400)

    if event.get("post_type") != "message" or event.get("message_type") != "private":
        return JSONResponse({"ok": True, "skipped": event.get("post_type")})

    uin = str(event.get("user_id") or "")
    allow = [str(x) for x in (conf.get("owner_uins") or [])]
    if allow and uin not in allow:
        _log.info("QQ：忽略非白名单用户 %s", uin)
        return JSONResponse({"ok": True, "skipped": "not_allowed"})
    if not allow:
        # 第一次用：把发消息的人记成主人，之后只回他
        conf["owner_uins"] = [uin]
        save_cfg(conf)
        _log.info("QQ：自动把 %s 记为主人", uin)

    raw_message = event.get("raw_message") or event.get("message") or ""
    if isinstance(raw_message, list):
        raw_message = " ".join(str(x) for x in raw_message)
    text = _clean_text(_cq_face_text(str(raw_message)))
    image = _download_data_url(_image_from_message(raw_message, event.get("message")))

    if not text and image is None:
        return JSONResponse({"ok": True, "skipped": "empty"})

    try:
        answer = reply_for(uin, text, image)
    except Exception as exc:
        _log.warning("QQ 回复失败：%s", exc)
        answer = "人家这边出了点小问题，等一下下再说？"

    send_private(uin, answer, conf)
    return JSONResponse({"ok": True, "replied": True})


@app.get("/health")
def health():
    conf = cfg()
    return {
        "ok": True,
        "enabled": conf.get("enabled"),
        "owner_uins": conf.get("owner_uins"),
        "api": conf.get("api"),
    }


# ---------------- 轮询模式（不依赖 NapCat 的事件推送） ----------------
SEEN_FILE = BASE / "qq_seen.json"

# 同一条话连着发（"捏捏昔涟小脸"×6）时，别让她一条条数着回
_REPEAT_MEMO: dict[str, tuple[str, int, float]] = {}


def _repeat_info(sid: str, text: str) -> int:
    """这句在本会话里连发了第几次（同样的文本、30 分钟内）。"""
    import time as _t

    key = sid or "-"
    now = _t.time()
    last, n, ts = _REPEAT_MEMO.get(key, ("", 0, 0.0))
    if last == text and now - float(ts or 0) < 1800:
        n += 1
    else:
        n = 1
    _REPEAT_MEMO[key] = (text, n, now)
    if len(_REPEAT_MEMO) > 200:
        _REPEAT_MEMO.clear()
    return n


POLL_SECONDS = 3.0
_self_id: int | None = None


def _seen_ids() -> set[str]:
    try:
        if SEEN_FILE.is_file():
            return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")).get("ids") or [])
    except Exception:
        pass
    return set()


def _save_seen(ids: set[str]) -> None:
    """存已读 id：按"数字大小"或"添加顺序"留最近的 400 条。

    原来用 sorted(ids)[-400:]（字典序）——QQ 的消息 id 位数不一样，
    10 位的 '1xxxxxxxxx' 会排到 9 位的 '9xxxxxxxx' 前面，于是**刚读过的新消息被挤掉**，
    下一轮又当成新的回一遍（"只发一次，回了六遍"就是这么来的）。
    """
    try:
        def _key(x: str):
            s = str(x)
            return (0, int(s)) if s.isdigit() else (1, s)

        SEEN_FILE.write_text(
            json.dumps({"ids": sorted(ids, key=_key)[-400:]}, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _login_self_id(conf: dict) -> int | None:
    global _self_id
    if _self_id:
        return _self_id
    try:
        data = _api("/get_login_info", {}, conf).get("data") or {}
        _self_id = int(data.get("user_id") or 0) or None
    except Exception:
        _self_id = None
    return _self_id


def _msg_text(msg: dict) -> str:
    raw = msg.get("raw_message") or ""
    if not raw and isinstance(msg.get("message"), list):
        raw = " ".join(str(x.get("data", {}).get("text", "")) for x in msg["message"] if isinstance(x, dict))
    return _clean_text(str(raw))


def _poll_once(conf: dict) -> None:
    self_id = _login_self_id(conf)
    if not self_id:
        return

    try:
        contacts = (_api("/get_recent_contact", {"count": 15}, conf).get("data") or [])
    except Exception:
        return

    seen = _seen_ids()
    seen_new = set(seen)

    # 候选：私聊、对方不是自己、对方发过消息
    cands = []
    for c in contacts:
        peer = c.get("peerUin")
        if c.get("chatType") != 1 or not peer:
            continue
        peer = str(peer)
        if peer == str(self_id):
            continue
        lm = c.get("lastestMsg") or {}
        sender = str((lm.get("sender") or {}).get("user_id") or "")
        if sender and sender != peer:
            continue
        cands.append((int(lm.get("time") or 0), peer))

    if not cands:
        return
    cands.sort(reverse=True)

    allow = [str(x) for x in (conf.get("owner_uins") or [])]
    if not allow:
        _log.info("QQ：白名单为空，先不回（候选发送者：%s）", ", ".join(p for _, p in cands[:3]))
        return

    # ---------- 群聊：只在被 @ 时回；群成员一律按访客对待 ----------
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
                text = _clean_text(_cq_face_text(raw))
                if not text:
                    continue

                # 先旁听：不管是不是叫她，都把这句话记下来（她看得到群聊）
                _snd = msg.get("sender") or {}
                remember_group(gid, str(_snd.get("card") or _snd.get("nickname") or sender)[:12], text)

                # 触发条件：@她，或者消息里提到她的名字
                at_me = f"[CQ:at,qq={self_id}]" in raw
                by_name = bool(conf.get("group_reply_by_name", True)) and any(
                    n in text for n in _HER_NAMES
                )
                if at_only and not (at_me or by_name):
                    continue
                if not at_only and not text:
                    continue

                # 限频：每个群每分钟最多 N 条
                if not _group_rate_ok(gid, int(conf.get("group_rate_per_min") or 3)):
                    _log.info("QQ 群（%s）：太快了，先不回", gid)
                    continue

                # 伙伴本人：认得他；其他人：访客
                is_owner = str(sender) in [str(x) for x in (conf.get("owner_uins") or [])]
                if is_owner and bool(conf.get("group_recognize_owner", True)):
                    _owner, _sid = "local", _group_session_id(gid, sender)
                else:
                    _owner, _sid = f"qq:{sender}", _group_session_id(gid, sender)

                # 上下文用旁听记录（比最近 10 条 API 历史更长、更连续）
                _heard = heard_lines(gid, 20)
                _gctx = (
                    "【群里刚才在聊】（这是群聊，你只看到最近这些，不知道全部前因。\n"
                    " 每行前面是说话的人；**别把甲的话安到乙头上**，拿不准就问「刚才是谁说的」）\n"
                    + "\n".join(_heard)
                    if _heard
                    else _group_context(gh.get("data", {}).get("messages") or [], str(self_id))
                )
                _log.info("QQ 群（%s/%s，%s）：%s", gid, sender, "主人" if _owner == "local" else "访客", text[:40])
                try:
                    _who = str(_snd.get("card") or _snd.get("nickname") or sender)[:12]
                    answer = reply_for(
                        sender,
                        f"【现在跟你说话的：{_who}】{text}",
                        None,
                        owner=_owner,
                        sid=_sid,
                        context=_gctx,
                    )
                except Exception as exc:
                    _log.warning("QQ 群回复失败：%s", exc)
                    answer = "人家这边有点小状况，等下再说呀"
                # 群里回话不 @ 人（要 @ 就把 group_at_reply 设成 true）
                _at = sender if bool(conf.get("group_at_reply", False)) else None
                send_group(gid, answer, at_uin=_at, conf=conf)

    for _, peer in cands:
        if peer not in allow:
            continue
        try:
            hist = _api("/get_friend_msg_history", {"user_id": int(peer), "count": 8}, conf)
        except Exception:
            continue
        msgs = ((hist.get("data") or {}).get("messages") or [])
        for msg in msgs:
            mid = str(msg.get("message_id") or "")
            if not mid or mid in seen_new:
                continue
            seen_new.add(mid)
            sender = str((msg.get("sender") or {}).get("user_id") or "")
            if sender != peer:
                continue
            text = _clean_text(_cq_face_text(_msg_text(msg)))
            image = _download_data_url(_image_from_message(msg.get("raw_message"), msg.get("message")))
            if not text and not image:
                continue
            _log.info("QQ 收到（%s）：%s", peer, text[:40])
            # 私聊也要分人：只有 owner_uins 里的才按主人对待，
            # 其他人一律访客（否则随便一个好友都能拿到你们的私事）
            _owners = [str(x) for x in (conf.get("owner_uins") or [])]
            _is_owner = str(peer) in _owners
            try:
                answer = reply_for(
                    peer, text, image, owner=("local" if _is_owner else f"qq:{peer}")
                )
            except Exception as exc:
                _log.warning("QQ 回复失败：%s", exc)
                answer = "人家这边有点小问题，等一下下再说？"
            send_private(peer, answer, conf)

    _save_seen(seen_new)


def _prime_seen(conf: dict) -> None:
    """把已有的历史消息标成已读，避免第一次启动就把老消息全回一遍。"""
    ids = _seen_ids()
    if ids:
        return
    collected: set[str] = set()
    for uin in (conf.get("owner_uins") or []):
        try:
            hist = _api("/get_friend_msg_history", {"user_id": int(uin), "count": 20}, conf)
        except Exception:
            continue
        for msg in ((hist.get("data") or {}).get("messages") or []):
            mid = str(msg.get("message_id") or "")
            if mid:
                collected.add(mid)
    if collected:
        _save_seen(collected)
        _log.info("QQ：已把 %d 条历史消息标记为已读", len(collected))


def poll_loop() -> None:
    import threading

    conf = cfg()
    if not conf.get("poll", True):
        _log.info("QQ 轮询已关闭")
        return
    _log.info("QQ 轮询启动（每 %.0f 秒问一次 NapCat）", POLL_SECONDS)
    try:
        _prime_seen(conf)
    except Exception as exc:
        _log.warning("QQ：标记历史失败（忽略）：%s", exc)
    # 启动时把已有消息标记为已读，避免把历史消息全回一遍
    try:
        _poll_once(dict(conf, owner_uins=[])) if False else None
    except Exception:
        pass
    while True:
        try:
            _poll_once(cfg())
        except Exception as exc:
            _log.warning("QQ 轮询异常：%s", exc)
        time.sleep(POLL_SECONDS)


def start_poller() -> None:
    import threading

    threading.Thread(target=poll_loop, daemon=True).start()


if __name__ == "__main__":
    import uvicorn

    start_poller()
    port = int(cfg().get("port") or 8790)
    print(f"[qq] 桥接服务 http://127.0.0.1:{port}  （NapCat 事件推送地址：/qq）", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
