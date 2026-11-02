"""昔涟后端 API（FastAPI）。

跑起来：
    py -m uvicorn api.main:app --host 127.0.0.1 --port 8787
    # 或者
    py -m api.main

然后打开 http://127.0.0.1:8787/ 有一个最简聊天页可以直接试；
http://127.0.0.1:8787/docs 是自动生成的接口文档（写小程序前端时对着它接）。

设计说明
- 令牌里带 owner，服务端据此做多用户隔离（桌面版是 "local"，小程序是 "wx:<openid>"）。
- 与桌面版共用 sessions.db 与向量库：owner 不同，互不可见。
- 生成是流式的：POST /api/chat (stream=true) 返回 NDJSON，
  或 GET /api/chat/stream 返回 SSE（H5 的 EventSource 用这个；
  小程序用 wx.request({enableChunked:true}) 读 NDJSON 那一条）。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import chat_service
import config
import focus
import fortune
import journal
import media
import proactive
import reporter
import text_utils
import trace_log
import tts
from api import jobs, settings, webui
from api.auth import current_owner, issue_token, verify_token
from api.schemas import (
    BlessingRequest,
    ChatRequest,
    ErrorReport,
    FocusRequest,
    FortuneRequest,
    LoginRequest,
    MemoryProbe,
    MilestoneRequest,
    MoodRequest,
    ProactiveSettings,
    ProfileAvatarRequest,
    SessionCreate,
    SessionRename,
    TtsRequest,
)
from memory_rag import rag
from session_store import store
from simple_agent.agent import MODEL

# 可以对外提供的图片资源（白名单，避免任意文件读取）
ASSET_FILES = {
    "xilian": "xilian_avatar.png",
    "user": "user.png",
    "logo": "logo.png",
}

app = FastAPI(
    title="昔涟 API",
    version="1.0.0",
    description="把昔涟的对话能力（人设 / 工具 / 记忆 / 语音）暴露成 HTTP，供小程序或 H5 使用。",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发期放开；上线时收紧到小程序/自有域名
    allow_methods=["*"],
    allow_headers=["*"],
)

settings.ensure_dirs()
settings.ensure_icons()
if config.STICKER_DIR.is_dir():
    app.mount("/static/stickers", StaticFiles(directory=str(config.STICKER_DIR)), name="stickers")
app.mount("/static/audio", StaticFiles(directory=str(settings.AUDIO_DIR)), name="audio")
app.mount("/static/icons", StaticFiles(directory=str(settings.ICON_DIR)), name="icons")
app.mount("/static/uploads", StaticFiles(directory=str(config.UPLOAD_DIR)), name="uploads")
app.mount("/static/avatars", StaticFiles(directory=str(config.AVATAR_DIR)), name="avatars")


# --------------------------------------------------------------------------
# 工具函数
# --------------------------------------------------------------------------
def _absolute(request: Request, path: str) -> str:
    """拼绝对地址（小程序必须用 https 绝对地址，不能用相对路径）。"""
    base = str(request.base_url).rstrip("/")
    return f"{base}{path}"


def _require_session(session_id: str, owner: str) -> dict:
    session = store.get_session(session_id, owner=owner)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在或不属于你")
    return session


# --------------------------------------------------------------------------
# 基础
# --------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict:
    """健康检查：顺便把「密钥配好了没」也报出来，方便自己确认环境变量有没有生效。"""
    return {
        "ok": True,
        "model": MODEL,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "memory_ready": rag.ready,
        "long_term_memory": config.long_term_memory_enabled(),
        "sessions_in_db": store.stats().get("sessions", 0),
        "wechat_configured": bool(settings.WECHAT_APPID and settings.WECHAT_SECRET),
        # 下面两个是给部署排查用的：false 就说明环境变量没生效（需要重新发布）
        "model_key_configured": bool(config.api_key()),
        "tts_key_configured": bool(os.getenv("MINIMAX_API_KEY")),
        "storage": store.mode,          # sqlite / mysql / memory
        "storage_detail": str(store.path),
        "jobs": jobs.stats(),
        "fortunes": fortune.stats(),
    }


@app.post("/api/login")
def login(body: LoginRequest) -> dict:
    """换取访问令牌。

    - 配了小程序凭证且传了 code -> 走微信 code2session，owner = wx:<openid>
    - 否则用 device_id（自用/开发模式），owner = dev:<哈希>
    """
    owner = None
    mode = "device"
    if body.code:
        owner = settings.owner_from_wechat(body.code)
        mode = "wechat"
        if owner is None and not settings.WECHAT_APPID:
            mode = "device"  # 没配凭证时退回设备模式，方便先跑通
    if owner is None:
        if not body.device_id:
            raise HTTPException(
                status_code=400,
                detail="未配置小程序凭证时请传 device_id；配置后请传 wx.login 的 code",
            )
        owner = settings.owner_from_device(body.device_id)
        mode = "device"

    return {
        "token": issue_token(owner),
        "owner": owner,
        "expires_in": settings.TOKEN_TTL_SECONDS,
        "mode": mode,
    }


# --------------------------------------------------------------------------
# 会话
# --------------------------------------------------------------------------
@app.get("/api/sessions")
def list_sessions(
    limit: int | None = None,
    offset: int = 0,
    owner: str = Depends(current_owner),
) -> dict:
    """会话列表。不带 limit 时若一条都没有，会自动建一个（首次使用体验）。"""
    if limit:
        sessions = store.list_sessions(owner=owner, limit=limit, offset=offset)
        return {"sessions": sessions, "created": None}

    sessions = store.list_sessions(owner=owner)
    if not sessions:
        session_id = store.create_session(owner=owner, title="昔涟的专属频道")
        sessions = store.list_sessions(owner=owner)
        return {"sessions": sessions, "created": session_id}
    return {"sessions": sessions, "created": None}


@app.post("/api/sessions/{session_id}/clear")
def clear_session(session_id: str, owner: str = Depends(current_owner)) -> dict:
    """清空某个会话的消息（保留会话本身）——对齐桌面版那个「清空」按钮。"""
    _require_session(session_id, owner)
    removed = store.clear_messages(session_id)
    return {"session_id": session_id, "cleared": int(removed)}


@app.get("/api/sessions/{session_id}/trace")
def session_trace(
    session_id: str,
    limit: int = 50,
    turn_id: str | None = None,
    owner: str = Depends(current_owner),
) -> dict:
    """回看执行轨迹（可按轮次过滤）。"""
    _require_session(session_id, owner)
    events = trace_log.read_events(session_id=session_id, turn_id=turn_id, limit=limit)
    return {"session_id": session_id, "events": events, "count": len(events)}


@app.post("/api/sessions")
def create_session(body: SessionCreate, owner: str = Depends(current_owner)) -> dict:
    session_id = store.create_session(title=body.title, owner=owner)
    return {"session": store.get_session(session_id, owner=owner)}


@app.patch("/api/sessions/{session_id}")
def rename_session(session_id: str, body: SessionRename, owner: str = Depends(current_owner)) -> dict:
    _require_session(session_id, owner)
    if not store.rename_session(session_id, body.title, owner=owner):
        raise HTTPException(status_code=400, detail="重命名失败")
    return {"session": store.get_session(session_id, owner=owner)}


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str, owner: str = Depends(current_owner)) -> dict:
    _require_session(session_id, owner)
    return {"deleted": bool(store.delete_session(session_id, owner=owner))}


@app.get("/api/sessions/{session_id}/messages")
def get_messages(
    session_id: str,
    limit: int = 50,
    before_id: int | None = None,
    owner: str = Depends(current_owner),
) -> dict:
    _require_session(session_id, owner)
    messages = store.get_messages(session_id)
    if before_id:
        messages = [m for m in messages if int(m.get("id") or 0) < before_id]
    limit = max(1, min(int(limit or 50), 200))
    return {
        "session": store.get_session(session_id, owner=owner),
        "messages": messages[-limit:],
        "total": len(messages),
    }


# --------------------------------------------------------------------------
# 对话
# --------------------------------------------------------------------------
@app.post("/api/chat")
def chat(body: ChatRequest, request: Request, owner: str = Depends(current_owner)):
    """一轮对话。stream=false 返回完整 JSON；stream=true 返回 NDJSON 流。"""
    if not body.stream:
        result = chat_service.run_turn(
            body.text,
            session_id=body.session_id,
            owner=owner,
            memory_scope=body.memory_scope,
            client_id=body.client_id,
            image=body.image,
        )
        if not result:
            raise HTTPException(status_code=500, detail="这一轮没有产生结果")
        return result

    def generate():
        for event in chat_service.stream_turn(
            body.text,
            session_id=body.session_id,
            owner=owner,
            memory_scope=body.memory_scope,
            client_id=body.client_id,
            image=body.image,
        ):
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --------------------------------------------------------------------------
# 两段式对话（给小程序/云调用用）
#
# 为什么要有它：微信云调用网关对单次请求有约 16 秒硬超时，
# 而一轮对话（草稿+润色两次模型调用）碰上冷启动或长回答就会超时。
# 拆成"提交任务 + 轮询结果"后，每次请求都很短，长回答再也不怕。
# --------------------------------------------------------------------------
@app.post("/api/chat/job")
def chat_job_start(body: ChatRequest, owner: str = Depends(current_owner)):
    """开始跑一轮对话，立刻返回任务号（毫秒级返回）。"""
    if not (body.text or "").strip() and not body.image:
        raise HTTPException(status_code=422, detail="文字和图片至少要有一个")
    return jobs.start_job(
        body.text,
        session_id=body.session_id,
        owner=owner,
        memory_scope=body.memory_scope,
        client_id=body.client_id,
        image=body.image,
    )


@app.get("/api/chat/job/{job_id}")
def chat_job_status(job_id: str, owner: str = Depends(current_owner)):
    """查任务进度/结果（客户端每隔约 1 秒问一次，每次请求都很快）。"""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail="任务不存在或已过期（实例可能重启过），请重新发送",
        )
    return job


@app.get("/api/chat/stream")
def chat_stream(
    text: str = "",
    session_id: str | None = None,
    memory_scope: str | None = None,
    client_id: str | None = None,
    owner: str = Depends(current_owner),
):
    """SSE 版本（浏览器 EventSource 用；小程序建议用 POST + NDJSON）。"""

    def generate():
        for event in chat_service.stream_turn(
            text,
            session_id=session_id,
            owner=owner,
            memory_scope=memory_scope,
            client_id=client_id,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --------------------------------------------------------------------------
# 语音 / 资源 / 记忆
# --------------------------------------------------------------------------
@app.post("/api/tts")
def make_tts(body: TtsRequest, request: Request, owner: str = Depends(current_owner)) -> dict:
    """把文字转成 mp3 并返回可访问的 URL（小程序用 InnerAudioContext 播放）。"""
    clean = text_utils.strip_markdown_for_tts(body.text)
    if not clean:
        raise HTTPException(status_code=400, detail="没有可朗读的内容")

    path = settings.audio_path_for(clean)
    if not path.is_file():
        audio = tts.synthesize(clean)
        if not audio:
            raise HTTPException(status_code=502, detail="语音生成失败（检查 MINIMAX_API_KEY）")
        try:
            path.write_bytes(audio)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"音频落盘失败：{exc}") from exc

    relative = f"/static/audio/{path.name}"
    return {"url": _absolute(request, relative), "path": relative, "cached": True}


@app.get("/api/assets/stickers")
def stickers(request: Request) -> dict:
    """贴纸清单：code 用于 [code] 暗号，aliases 是等价写法（如 surprise -> superise）。"""
    items = []
    for code in text_utils.available_sticker_codes():
        aliases = [key for key, value in text_utils.STICKER_ALIASES.items() if value == code and key != code]
        items.append(
            {
                "code": code,
                "aliases": aliases,
                "url": _absolute(request, f"/static/stickers/{code}.png"),
            }
        )
    return {"stickers": items, "count": len(items)}


@app.get("/api/memories")
def list_memories(
    limit: int = 50,
    offset: int = 0,
    owner: str = Depends(current_owner),
) -> dict:
    """列出长期记忆条目（给「记忆管理」界面用）。"""
    items = rag.list_memories(owner=owner, limit=limit, offset=offset)
    return {"memories": items, "count": len(items)}


@app.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: str, owner: str = Depends(current_owner)) -> dict:
    """删掉某条记忆（错记时当场纠正）。"""
    if not rag.delete_memory(memory_id, owner=owner):
        raise HTTPException(status_code=404, detail="记忆不存在或不属于你")
    return {"deleted": True, "id": memory_id}


@app.get("/api/assets/avatar/{key}")
def avatar(key: str, token: str | None = None):
    """头像图片。

    - `xilian`（她）与 `logo`：**固定文件，任何人都改不了**（要换只能替换文件后重新部署）
    - `user`（伙伴）：如果这个令牌对应的用户设置过自己的头像，就返回那张；
      没设置过（或没带令牌）就返回默认的 user.png
    """
    if key == "user":
        owner = verify_token(token)
        if owner:
            custom = store.get_meta(f"avatar:{owner}")
            if custom:
                filename = str(custom).rsplit("/", 1)[-1]
                candidate = config.AVATAR_DIR / filename
                if candidate.is_file():
                    return FileResponse(str(candidate))

    filename = ASSET_FILES.get(key)
    path = config.BASE_DIR / filename if filename else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="没有这个图片资源")
    return FileResponse(str(path))


@app.post("/api/profile/avatar")
def set_avatar(body: ProfileAvatarRequest, owner: str = Depends(current_owner)) -> dict:
    """设置**你自己的**头像（每人一份，别人看不到你的设置）。

    注意：这里**只能改用户自己的头像** —— 昔涟的头像没有对应的写入接口，
    任何人（包括你）都无法通过 API 改她。
    """
    url = media.save_data_url(body.image, config.AVATAR_DIR, "/static/avatars", max_side=256, quality=88)
    if not url:
        raise HTTPException(status_code=400, detail="图片无法解析（请换一张 jpg/png 试试）")

    store.set_meta(f"avatar:{owner}", url)
    config.get_logger().info("用户更新了自己的头像：%s -> %s", owner, url)
    return {"ok": True, "owner": owner, "url": url}


@app.delete("/api/profile/avatar")
def reset_avatar(owner: str = Depends(current_owner)) -> dict:
    """恢复默认头像（同样只影响自己）。"""
    store.set_meta(f"avatar:{owner}", "")
    return {"ok": True, "owner": owner}


# --------------------------------------------------------------------------
# 涟漪签（每日占卜）
# 一天一签：按（人 + 日期）确定性抽取，重复抽永远同一支；不落记忆、不调模型。
# --------------------------------------------------------------------------
@app.get("/api/fortune")
def fortune_today(owner: str = Depends(current_owner)) -> dict:
    """看今天的签（不写入聊天记录）。"""
    return fortune.draw(owner=owner)


@app.post("/api/fortune")
def fortune_draw(
    body: FortuneRequest, session_id: str | None = None, owner: str = Depends(current_owner)
) -> dict:
    """抽签；给了会话就把这支签当成"她发的一条消息"存进去。"""
    result = fortune.draw(owner=owner)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "抽签失败")

    target = body.session_id or session_id
    if target and body.save:
        session = store.get_session(target, owner=owner)
        if not session:
            raise HTTPException(status_code=404, detail="会话不存在或不属于你")
        turn_id = trace_log.new_turn_id()
        text = "人家替你摇了摇签筒～\n\n" + result["text"]
        message_id = store.add_message(target, "assistant", text, turn_id=turn_id)
        trace_log.log_event(
            {"event": "fortune_drawn", "day": result.get("day"), "source": result.get("source"), "owner": owner},
            turn_id=turn_id,
        )
        result.update({"session_id": target, "message_id": message_id, "text": text})

    return result


@app.get("/api/fortune/blessings")
def blessing_list(owner: str = Depends(current_owner)) -> dict:
    """看看自己写过哪些（写错了可以删）。"""
    items = fortune.my_blessings(owner=owner)
    return {"count": len(items), "items": items}


@app.post("/api/fortune/blessings")
def blessing_add(body: BlessingRequest, owner: str = Depends(current_owner)) -> dict:
    """写一句，加进自己的签池（以后抽签有机会抽到）。"""
    result = fortune.add_blessing(body.text, owner=owner)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "保存失败")
    return result


@app.delete("/api/fortune/blessings")
def blessing_remove(text: str, owner: str = Depends(current_owner)) -> dict:
    """删掉自己写过的一句。"""
    result = fortune.remove_blessing(text, owner=owner)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error") or "没找到")
    return result


# --------------------------------------------------------------------------
# 她的留言（一天最多一条，可开关）
# 你打开小程序时问一次"该不该留"；该留就现场生成（1 次模型调用），写进最近那个会话。
# --------------------------------------------------------------------------
@app.get("/api/proactive")
def proactive_status(owner: str = Depends(current_owner)) -> dict:
    """只看状态（不会生成任何内容）。"""
    return proactive.status(owner=owner)


@app.put("/api/proactive")
def proactive_toggle(body: ProactiveSettings, owner: str = Depends(current_owner)) -> dict:
    """开关「她会主动给你留言」。"""
    proactive.set_enabled(owner, body.enabled)
    return {"ok": True, "enabled": proactive.enabled(owner)}


@app.post("/api/proactive/check")
def proactive_check(owner: str = Depends(current_owner)) -> dict:
    """打开小程序时调一次：该留就留（会花 1 次模型调用），不该留立刻返回。"""
    return proactive.check(owner=owner)


# --------------------------------------------------------------------------
# 情绪花圃 + 纪念日（时间线）
# --------------------------------------------------------------------------
@app.get("/api/garden")
def garden(days: int = 30, owner: str = Depends(current_owner)) -> dict:
    """花圃：今天种了什么、最近 N 天的花、本周统计（顺带把六种花的选择交给前端）。"""
    data = journal.garden(owner, days=days)
    data["options"] = journal.options()
    return data


@app.post("/api/garden")
def plant_mood(body: MoodRequest, owner: str = Depends(current_owner)) -> dict:
    """种下/改掉今天的心情花（同一人同一天只有一朵）。"""
    result = journal.plant(owner, body.mood, note=body.note, day=body.day)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "没种下去")
    return result


@app.get("/api/milestones")
def milestone_list(owner: str = Depends(current_owner)) -> dict:
    """所有纪念日（含自动计算的"第一次和你说话"）。"""
    return {"items": journal.items(owner)}


@app.post("/api/milestones")
def milestone_add(body: MilestoneRequest, owner: str = Depends(current_owner)) -> dict:
    """记住今天（或某个日子）。"""
    result = journal.add(owner, body.title, day=body.day, repeat=body.repeat)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "没存下来")
    return result


@app.delete("/api/milestones/{milestone_id}")
def milestone_remove(milestone_id: int, owner: str = Depends(current_owner)) -> dict:
    result = journal.remove(owner, milestone_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail="这条纪念日不存在或不属于你")
    return result


# --------------------------------------------------------------------------
# 轻量专注（番茄钟）
# --------------------------------------------------------------------------
def _save_her_line(session_id: str | None, text: str, owner: str) -> int:
    """把她的一句话写进会话（可选），并留一条轨迹。"""
    if not session_id or not text:
        return 0
    if not store.get_session(session_id, owner=owner):
        return 0
    turn_id = trace_log.new_turn_id()
    message_id = store.add_message(session_id, "assistant", text, turn_id=turn_id)
    trace_log.log_event(
        {"event": "focus_line", "owner": owner, "session_id": session_id, "text": text[:80]},
        turn_id=turn_id,
    )
    return message_id


@app.get("/api/focus")
def focus_status(owner: str = Depends(current_owner)) -> dict:
    """当前有没有在专注（客户端重开小程序时据此恢复倒计时）。"""
    return focus.status(owner=owner)


@app.post("/api/focus")
def focus_start(body: FocusRequest, owner: str = Depends(current_owner)) -> dict:
    """开始专注（不花模型调用，用固定语气的那句话）。"""
    result = focus.start(owner, minutes=body.minutes, task=body.task or "")
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "没能开始")
    result["message_id"] = _save_her_line(body.session_id, result.get("line") or "", owner)
    return result


@app.post("/api/focus/finish")
def focus_finish(session_id: str | None = None, owner: str = Depends(current_owner)) -> dict:
    """结束专注：记一次、并让她夸一句。"""
    result = focus.finish(owner)
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error") or "现在没有进行中的专注")
    result["message_id"] = _save_her_line(session_id, result.get("line") or "", owner)
    return result


@app.delete("/api/focus")
def focus_cancel(owner: str = Depends(current_owner)) -> dict:
    """放弃这一次（不记入统计）。"""
    return focus.cancel(owner)


# --------------------------------------------------------------------------
# 客户端错误上报（帮我们定位"别人的 bug"）
# 只记错误本身（接口/文字/时间/设备），不记聊天内容。
# --------------------------------------------------------------------------
@app.post("/api/report")
def report_error(
    body: ErrorReport,
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None),
) -> dict:
    """小程序出错时自动上报。不需要登录（可能还没登录就出错了），有令牌就顺手带上归属。"""
    owner = verify_token(_pick_token(authorization, token)) or ""
    if not _report_allowed():
        return {"ok": True, "skipped": True}   # 太频繁：静默丢弃，避免死循环刷爆
    reporter.report(
        kind=body.kind,
        path=body.path,
        message=body.message,
        detail=body.detail,
        owner=owner,
        device=body.device,
    )
    return {"ok": True}


@app.get("/api/reports")
def report_list(
    lines: int = 50,
    x_admin_key: str | None = Header(default=None),
) -> dict:
    """看最近上报的错误。需要管理密钥（未配置则 404，什么都不暴露）。"""
    if not settings.ADMIN_KEY:
        raise HTTPException(status_code=404, detail="未配置管理密钥")
    if (x_admin_key or "") != settings.ADMIN_KEY:
        raise HTTPException(status_code=403, detail="管理密钥不对")
    items = reporter.tail(max(1, min(int(lines), 500)))
    return {"count": len(items), "items": items, "file": reporter.stats()}


def _pick_token(authorization: str | None, token: str | None) -> str | None:
    """从 Authorization: Bearer xxx 或 ?token= 里取令牌（上报接口允许没有令牌）。"""
    if token:
        return token
    if not authorization:
        return None
    parts = authorization.split()
    return parts[1] if len(parts) == 2 and parts[0].lower() == "bearer" else authorization.strip()


_report_window: list[float] = []


def _report_allowed(limit_per_minute: int = 60) -> bool:
    """简单限流：一分钟最多记 N 条（防止客户端死循环刷爆磁盘）。"""
    now = time.time()
    cut = now - 60
    while _report_window and _report_window[0] < cut:
        _report_window.pop(0)
    if len(_report_window) >= limit_per_minute:
        return False
    _report_window.append(now)
    return True


@app.get("/api/memory/stats")
def memory_stats(session_id: str | None = None, owner: str = Depends(current_owner)) -> dict:
    counts = rag.counts(owner=owner)
    info = {
        "memory": counts.get("memory", 0),
        "lore": counts.get("lore", 0),
        "memory_ready": counts.get("ready", False),
        "long_term_memory": config.long_term_memory_enabled(),
        "sessions": len(store.list_sessions(owner=owner)),
        "summaries": store.count_summaries(session_id) if session_id else 0,
    }
    if session_id:
        _require_session(session_id, owner)
    return info


@app.post("/api/memory/probe")
def memory_probe(body: MemoryProbe, owner: str = Depends(current_owner)) -> dict:
    """检索长期记忆（用来验证记忆确实被存下、也确实能被调用）。"""
    scoped = body.session_id if (body.memory_scope == config.MEMORY_SCOPE_SESSION) else None
    if scoped:
        _require_session(scoped, owner)
    hit = rag.recall(body.query, n_memory=3, n_lore=2, session_id=scoped, owner=owner)
    return {
        "memory_hits": hit.get("memory_hits", 0),
        "lore_hits": hit.get("lore_hits", 0),
        "text": (hit.get("memory") or "") + (hit.get("lore") or ""),
    }


# --------------------------------------------------------------------------
# 最简聊天页（浏览器里直接验证 API 是否正常）
# --------------------------------------------------------------------------
# 聊天页放在 api/webui.py（纯 HTML+JS），这里只负责挂路由
PAGE = webui.PAGE


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


# --------------------------------------------------------------------------
# PWA：清单 + Service Worker（加到手机主屏、离线可开）
# --------------------------------------------------------------------------
MANIFEST = {
    "name": "昔涟",
    "short_name": "昔涟",
    "description": "和昔涟聊天（接口版）",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#fff0f5",
    "theme_color": "#fff0f5",
    "lang": "zh-CN",
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {
            "src": "/static/icons/maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}

SERVICE_WORKER = """/* 昔涟 PWA：外壳缓存 + 网络优先；/api/ 一律走网络，不缓存对话数据 */
const CACHE = 'xilian-shell-v1';
const SHELL = ['/', '/manifest.webmanifest', '/static/icons/icon-192.png', '/static/stickers/love.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return;   // 接口/对话数据绝不缓存
  event.respondWith(
    fetch(request)
      .then((response) => {
        const copy = response.clone();
        caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => {});
        return response;
      })
      .catch(() => caches.match(request).then((hit) => hit || caches.match('/')))
  );
});
"""


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(MANIFEST, media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return Response(SERVICE_WORKER, media_type="application/javascript")


if __name__ == "__main__":
    import uvicorn

    config.get_logger().info("启动 API：http://%s:%s", settings.API_HOST, settings.API_PORT)
    uvicorn.run(app, host=settings.API_HOST, port=settings.API_PORT)
