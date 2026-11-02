"""后端 API 的离线自检：不联网、不调用大模型，验证接口与多用户隔离。

用法：
    python api_selftest.py

它会：把库/向量库/日志指向临时目录 → 在后台线程起一个真的 uvicorn →
用 requests 打一遍所有接口（对话部分把 react/TTS 换成假的，避免花额度）→ 打印结果。

覆盖点
1. 健康检查、登录换令牌、未带令牌被拒（401）
2. 会话 CRUD 与消息读取
3. **多用户隔离**：两个 owner 互相看不到会话与记忆
4. 对话落库：一轮对话后消息 +2、trace 有记录、长期记忆写入
5. 流式：NDJSON（小程序用）与 SSE（H5 用）
6. 贴纸资源、TTS 落盘与 URL、记忆统计/检索
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="xilian_api_"))

# 自检必须是"封闭"的：不允许连到真实 MySQL（否则测试数据会写进云端库）
for _mysql_var in ("MYSQL_ADDRESS", "MYSQL_USERNAME", "MYSQL_PASSWORD", "MYSQL_DATABASE"):
    os.environ.pop(_mysql_var, None)

import config  # noqa: E402

config.CHAT_HISTORY_FILE = TMP / "chat_history.json"
config.SESSION_DB = TMP / "sessions.db"
config.SUMMARY_FILE = TMP / "summaries.json"
config.SUMMARY_LOG_FILE = TMP / "summaries_v2.json"
config.MEMORY_STATE_FILE = TMP / "memory_state.json"
config.CHROMA_DIR = TMP / "chroma_db"

import trace_log  # noqa: E402

trace_log.TRACE_PATH = TMP / "trace.jsonl"

import api.settings as api_settings  # noqa: E402

api_settings.STATIC_DIR = TMP / "static_api"
api_settings.AUDIO_DIR = api_settings.STATIC_DIR / "audio"
api_settings.SECRET_FILE = TMP / "api_secret.key"
api_settings.ADMIN_KEY = "selftest-admin-key"     # 只有自检里有，方便测「错误上报」的查看接口

import config as _cfg_reports  # noqa: E402

_cfg_reports.REPORTS_FILE = TMP / "reports.jsonl"
_cfg_reports.BLESSINGS_FILE = TMP / "user_blessings.json"
_cfg_reports.UPLOAD_DIR = TMP / "static_api" / "uploads"
_cfg_reports.AVATAR_DIR = TMP / "static_api" / "avatars"

import api.main as api_main  # noqa: E402
import chat_service  # noqa: E402
import requests  # noqa: E402
import uvicorn  # noqa: E402
from memory_rag import rag  # noqa: E402
from session_store import store  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []


class SkipCheck(Exception):
    pass


def check(name: str):
    def deco(fn):
        try:
            fn()
            RESULTS.append((name, "PASS", ""))
        except SkipCheck as exc:
            RESULTS.append((name, "SKIP", str(exc)))
        except AssertionError as exc:
            RESULTS.append((name, "FAIL", str(exc)))
        except Exception as exc:  # noqa: BLE001
            if os.getenv("XILIAN_API_TEST_DEBUG"):
                traceback.print_exc()
            RESULTS.append((name, "ERROR", f"{type(exc).__name__}: {exc}"))
        return fn

    return deco


# --------------------------------------------------------------------------
# 起服务
# --------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


PORT = free_port()
BASE = f"http://127.0.0.1:{PORT}"

# 把模型调用换成假的（这一步只为验证接口与存储，不产生任何外部请求）
SUMMARY_TEXT = "这是自检用的假回答"


def fake_react(
    task,
    history=None,
    max_steps=8,
    turn_id=None,
    session_id=None,
    memory_scope=None,
    owner=None,
    image=None,
):
    # 模仿真实 react：往 trace.jsonl 写带 session_id 的轨迹，好让 /trace 接口有数据可查
    import trace_log as _trace

    _trace.log_event(
        {"event": "turn_start", "task": task, "session_id": session_id, "owner": owner}, turn_id=turn_id
    )
    _trace.log_event(
        {"event": "turn_end", "status": "completed", "session_id": session_id}, turn_id=turn_id
    )

    def stream():
        yield "你好呀，"
        yield f"伙伴♪（收到：{task[:8]}）"

    return {
        "answer_stream": stream(),
        "trace": [
            {"event": "turn_start", "task": task, "owner": owner},
            {"event": "turn_end", "status": "completed"},
        ],
        "status": "completed",
        "turn_id": turn_id or "selftest",
    }


chat_service.react = fake_react
api_main.tts.synthesize = lambda text, timeout=60: b"ID3FAKE-MP3-BYTES"

_server = uvicorn.Server(uvicorn.Config(api_main.app, host="127.0.0.1", port=PORT, log_level="warning"))
_thread = threading.Thread(target=_server.run, daemon=True)
_thread.start()

for _ in range(60):
    try:
        if requests.get(f"{BASE}/api/health", timeout=1).status_code == 200:
            break
    except Exception:
        time.sleep(0.25)
else:
    print("❌ 服务没起来")
    sys.exit(2)


def post(path: str, payload: dict, token: str | None = None, **kw):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return requests.post(f"{BASE}{path}", json=payload, headers=headers, timeout=60, **kw)


def get(path: str, token: str | None = None, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return requests.get(f"{BASE}{path}", headers=headers, timeout=60, **kw)


def login(device: str) -> tuple[str, str]:
    response = post("/api/login", {"device_id": device})
    assert response.status_code == 200, response.text
    data = response.json()
    return data["token"], data["owner"]


# --------------------------------------------------------------------------
# 用例
# --------------------------------------------------------------------------
@check("健康检查 / 登录 / 鉴权")
def _():
    health = get("/api/health").json()
    assert health["ok"] is True and health["model"], health

    token_a, owner_a = login("selftest-device-A")
    assert owner_a.startswith("dev:"), owner_a
    assert len(token_a.split(".")) == 2, token_a

    assert get("/api/sessions").status_code == 401, "没带令牌不该放行"
    assert get("/api/sessions", token="bad.token").status_code == 401, "伪造令牌不该放行"


@check("会话 CRUD + 消息读取")
def _():
    token, _owner = login("selftest-device-A")
    first = get("/api/sessions", token=token).json()
    assert first["created"], "首次应当自动建一个会话"
    session_id = first["created"]

    created = post("/api/sessions", {"title": "自检会话"}, token=token).json()["session"]
    assert created["title"] == "自检会话", created

    renamed = requests.patch(
        f"{BASE}/api/sessions/{created['id']}",
        json={"title": "改过的名字"},
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    ).json()["session"]
    assert renamed["title"] == "改过的名字", renamed

    msgs = get(f"/api/sessions/{session_id}/messages", token=token).json()
    assert msgs["total"] == 0 and msgs["messages"] == [], msgs

    assert get(f"/api/sessions/{session_id}/messages").status_code == 401
    assert requests.delete(
        f"{BASE}/api/sessions/{created['id']}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    ).json()["deleted"] is True


@check("多用户隔离：会话互不可见")
def _():
    token_a, _ = login("selftest-device-A")
    token_b, owner_b = login("selftest-device-B")

    sessions_a = {s["id"] for s in get("/api/sessions", token=token_a).json()["sessions"]}
    sessions_b = {s["id"] for s in get("/api/sessions", token=token_b).json()["sessions"]}
    assert sessions_a and sessions_b, (sessions_a, sessions_b)
    assert not (sessions_a & sessions_b), f"{owner_b} 看到了别人的会话"

    victim = next(iter(sessions_a))
    assert get(f"/api/sessions/{victim}/messages", token=token_b).status_code == 404, "越权读取没被拦住"
    assert requests.patch(
        f"{BASE}/api/sessions/{victim}",
        json={"title": "偷改"},
        headers={"Authorization": f"Bearer {token_b}"},
        timeout=30,
    ).status_code == 404
    assert requests.delete(
        f"{BASE}/api/sessions/{victim}",
        headers={"Authorization": f"Bearer {token_b}"},
        timeout=30,
    ).status_code == 404
    assert store.list_sessions(owner="dev:" + "0" * 16) == [], "不存在的 owner 不该有会话"


@check("对话：落库 + 长期记忆 + trace（非流式）")
def _():
    token, owner = login("selftest-device-A")
    session_id = get("/api/sessions", token=token).json()["sessions"][0]["id"]

    result = post(
        "/api/chat",
        {"text": "自检：你喜欢什么颜色呀？", "session_id": session_id, "stream": False},
        token=token,
    ).json()
    assert result["type"] == "done", result
    assert result["text"].startswith("你好呀"), result
    assert result["status"] == "completed", result
    assert result["saved"] is True
    assert [e.get("event") for e in result["trace"]][:1] == ["turn_start"], result["trace"]

    messages = get(f"/api/sessions/{session_id}/messages", token=token).json()["messages"]
    assert len(messages) == 2, messages
    assert messages[0]["role"] == "user" and messages[1]["role"] == "assistant", messages
    assert messages[1]["content"] == result["text"]


@check("对话：NDJSON 流（小程序用）")
def _():
    token, _ = login("selftest-device-A")
    session_id = get("/api/sessions", token=token).json()["sessions"][0]["id"]

    with requests.post(
        f"{BASE}/api/chat",
        json={"text": "自检流式", "session_id": session_id, "stream": True},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=60,
        stream=True,
    ) as response:
        assert response.status_code == 200, response.text
        assert "ndjson" in response.headers.get("content-type", ""), response.headers
        events = [json.loads(line) for line in response.iter_lines(decode_unicode=True) if line.strip()]

    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done", kinds
    assert kinds.count("delta") >= 2, kinds
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    assert text == events[-1]["text"], (text, events[-1]["text"])


@check("对话：SSE 流（H5 用，支持 ?token=）")
def _():
    token, _ = login("selftest-device-A")
    session_id = get("/api/sessions", token=token).json()["sessions"][0]["id"]

    with requests.get(
        f"{BASE}/api/chat/stream",
        params={"text": "自检SSE", "session_id": session_id, "token": token},
        timeout=60,
        stream=True,
    ) as response:
        assert response.status_code == 200, response.text
        assert "text/event-stream" in response.headers.get("content-type", ""), response.headers
        payloads = [
            json.loads(line[len("data: "):])
            for line in response.iter_lines(decode_unicode=True)
            if line and line.startswith("data: ")
        ]
    assert payloads and payloads[-1]["type"] == "done", payloads[-2:]


@check("贴纸资源 + TTS 落盘 + 记忆统计/检索")
def _():
    token, _ = login("selftest-device-A")

    stickers = get("/api/assets/stickers", token=token).json()
    assert stickers["count"] > 0, stickers
    codes = {item["code"]: item for item in stickers["stickers"]}
    assert "happy" in codes and codes["happy"]["url"].startswith("http"), codes.get("happy")
    assert any("surprise" in item["aliases"] for item in stickers["stickers"]), "surprise 别名没带上"
    assert requests.get(codes["happy"]["url"], timeout=30).status_code == 200, "贴纸静态地址打不开"

    spoken = post("/api/tts", {"text": "自检语音[happy]"}, token=token).json()
    assert spoken["url"].startswith("http") and spoken["url"].endswith(".mp3"), spoken
    audio = requests.get(spoken["url"], timeout=30)
    assert audio.status_code == 200 and audio.content.startswith(b"ID3"), audio.content[:16]

    stats = get("/api/memory/stats", token=token).json()
    assert stats["sessions"] >= 1, stats

    probe = post("/api/memory/probe", {"query": "喜欢什么颜色"}, token=token).json()
    assert "memory_hits" in probe and "lore_hits" in probe, probe


@check("记忆按 owner 隔离（向量库层面）")
def _():
    if not rag.ready:
        raise SkipCheck(f"向量库不可用：{rag.error}")

    assert rag.add_memory("自检：A 的秘密是蓝色", "人家记住啦", owner="dev:aaa") is True
    assert rag.add_memory("自检：B 的秘密是绿色", "人家也记住啦", owner="dev:bbb") is True

    hit_a = rag.recall("秘密是什么颜色", n_memory=5, n_lore=0, owner="dev:aaa")
    assert hit_a["memory_hits"] >= 1, hit_a
    assert "蓝色" in hit_a["memory"] and "绿色" not in hit_a["memory"], hit_a["memory"]

    hit_b = rag.recall("秘密是什么颜色", n_memory=5, n_lore=0, owner="dev:bbb")
    assert "绿色" in hit_b["memory"] and "蓝色" not in hit_b["memory"], hit_b["memory"]

    stats_a = rag.counts(owner="dev:aaa")
    assert stats_a["memory"] >= 1, stats_a


@check("新增接口：会话分页 / 头像 / 轨迹 / 记忆管理 / 清空消息")
def _():
    token, _ = login("selftest-device-A")
    sessions = get("/api/sessions", token=token).json()["sessions"]
    session_id = sessions[0]["id"]

    # 会话分页
    page = get("/api/sessions?limit=1&offset=0", token=token).json()
    assert len(page["sessions"]) <= 1, page

    # 头像（白名单）
    avatar = requests.get(f"{BASE}/api/assets/avatar/xilian", timeout=30)
    assert avatar.status_code == 200 and avatar.content[:8] == b"\x89PNG\r\n\x1a\n", avatar.status_code
    assert requests.get(f"{BASE}/api/assets/avatar/../../etc/passwd", timeout=30).status_code == 404
    assert requests.get(f"{BASE}/api/assets/avatar/nope", timeout=30).status_code == 404

    # 先聊一句，保证有消息与轨迹
    result = post("/api/chat", {"text": "自检：清空与轨迹", "session_id": session_id}, token=token).json()
    assert result["type"] == "done", result

    # 轨迹接口
    trace = get(f"/api/sessions/{session_id}/trace?limit=20", token=token).json()
    assert trace["count"] >= 1, trace
    assert all(event.get("session_id") == session_id for event in trace["events"]), trace["events"][:2]
    assert any(event.get("event") == "turn_start" for event in trace["events"]), trace["events"]
    token_b, _ = login("selftest-device-B")
    assert get(f"/api/sessions/{session_id}/trace", token=token_b).status_code == 404, "越权看轨迹没被拦"

    # 记忆列表 + 删除（含越权）；长期记忆关闭时这段按"空列表"验证
    if config.long_term_memory_enabled():
        memories = get("/api/memories?limit=5", token=token).json()
        assert memories["count"] >= 1, memories
        target_id = memories["memories"][0]["id"]
        assert requests.delete(
            f"{BASE}/api/memories/{target_id}",
            headers={"Authorization": f"Bearer {token_b}"},
            timeout=30,
        ).status_code == 404, "别人的记忆不该删得掉"
        assert requests.delete(
            f"{BASE}/api/memories/{target_id}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        ).json()["deleted"] is True
        assert all(
            item["id"] != target_id for item in get("/api/memories?limit=10", token=token).json()["memories"]
        )
    else:
        memories = get("/api/memories?limit=5", token=token).json()
        assert memories["count"] == 0 and memories["memories"] == [], memories
        stats = get(f"/api/memory/stats?session_id={session_id}", token=token).json()
        assert stats["long_term_memory"] is False and stats["memory"] == 0, stats
        assert post("/api/memory/probe", {"query": "随便问问"}, token=token).json()["memory_hits"] == 0

    # 清空消息但保留会话
    cleared = post(f"/api/sessions/{session_id}/clear", {}, token=token).json()
    assert cleared["cleared"] >= 2, cleared
    after = get(f"/api/sessions/{session_id}/messages", token=token).json()
    assert after["total"] == 0, after
    assert any(s["id"] == session_id for s in get("/api/sessions", token=token).json()["sessions"]), "清空不该删掉会话"


@check("幂等：同一条消息重发不会重复落库（自动重试不产生重复消息）")
def _():
    token, _ = login("selftest-device-A")
    # 用自己独立的会话来测，避免受其它用例残留消息的影响
    session_id = post("/api/sessions", {"title": "幂等用例"}, token=token).json()["session"]["id"]
    client_id = "selftest-idempotent-1"
    marker = "幂等测试：我这句话只会出现一次"

    first = post(
        "/api/chat",
        {"text": marker, "session_id": session_id, "client_id": client_id},
        token=token,
    ).json()
    assert first["type"] == "done", first
    assert first.get("duplicate") is not True

    before = get(f"/api/sessions/{session_id}/messages", token=token).json()
    user_messages = [m for m in before["messages"] if m["role"] == "user" and marker in m["content"]]
    assert len(user_messages) == 1, user_messages

    # 同一条消息（同一个 client_id）再发一次：应复用上次回复，不再插消息
    second = post(
        "/api/chat",
        {"text": marker, "session_id": session_id, "client_id": client_id},
        token=token,
    ).json()
    assert second.get("duplicate") is True, second
    assert second["text"] == first["text"], (second["text"], first["text"])

    after = get(f"/api/sessions/{session_id}/messages", token=token).json()
    assert after["total"] == before["total"], f"重发后消息数变了：{before['total']} -> {after['total']}"
    assert len([m for m in after["messages"] if m["role"] == "user"]) == 1, after["messages"]


@check("两段式对话：提交任务 + 轮询取结果（绕开云调用 16 秒超时）")
def _():
    token, _ = login("selftest-device-A")
    session_id = get("/api/sessions", token=token).json()["sessions"][0]["id"]

    started = post(
        "/api/chat/job",
        {"text": "两段式接口自检", "session_id": session_id, "client_id": "selftest-job-1"},
        token=token,
    ).json()
    job_id = started.get("job_id")
    assert job_id, started
    assert started["status"] == "running", started

    # 轮询（离线自检里 react 是假的，所以很快就 done）
    job = None
    for _ in range(40):
        job = get(f"/api/chat/job/{job_id}", token=token).json()
        if job.get("status") in ("done", "error"):
            break
        time.sleep(0.25)

    assert job and job["status"] == "done", job
    assert job["text"].startswith("你好呀"), job
    assert job.get("session_id") == session_id, job
    assert job.get("elapsed_ms") is not None, job

    messages = get(f"/api/sessions/{session_id}/messages", token=token).json()
    assert any(m["content"].startswith("你好呀") for m in messages["messages"]), messages["messages"][-2:]

    # 不存在的任务号 → 404（客户端据此提示重发）
    assert get("/api/chat/job/nonexistent", token=token).status_code == 404
    # 健康检查里能看到任务统计
    assert "jobs" in get("/api/health").json()


@check("识图：发图给她 + 图片落盘可访问 + 消息里记录图片")
def _():
    import base64 as _b64
    import io as _io

    from PIL import Image as _Image

    # 造一张 1x1 也行，但为了让"真的能解码"有意义，用 8x8
    buffer = _io.BytesIO()
    _Image.new("RGB", (8, 8), (200, 60, 120)).save(buffer, format="PNG")
    data_url = "data:image/png;base64," + _b64.b64encode(buffer.getvalue()).decode()

    token, _ = login("selftest-device-A")
    session_id = get("/api/sessions", token=token).json()["sessions"][0]["id"]

    result = post(
        "/api/chat",
        {"text": "看看这张图", "session_id": session_id, "client_id": "selftest-image-1", "image": data_url},
        token=token,
    ).json()
    assert result["type"] == "done", result
    assert result.get("image_url"), result

    # 图片能通过静态地址取到
    fetched = requests.get(BASE + result["image_url"], timeout=20)
    assert fetched.status_code == 200, fetched.status_code
    assert fetched.headers.get("content-type", "").startswith("image/"), fetched.headers

    # 消息里记录了图片地址（刷新后还能看到图）
    messages = get(f"/api/sessions/{session_id}/messages", token=token).json()["messages"]
    with_image = [m for m in messages if m.get("image_url")]
    assert with_image, messages[-2:]

    # 只有图片、没有文字也应该能发（她看到图就会说话）
    only_image = post(
        "/api/chat", {"text": "", "session_id": session_id, "image": data_url}, token=token
    ).json()
    assert only_image["type"] == "done", only_image


@check("头像：只能改自己的，改不了她的")
def _():
    import base64 as _b64
    import io as _io

    from PIL import Image as _Image

    token_a, _ = login("selftest-device-A")
    token_b, _ = login("selftest-device-B")

    def png(color):
        buffer = _io.BytesIO()
        _Image.new("RGB", (16, 16), color).save(buffer, format="PNG")
        return "data:image/png;base64," + _b64.b64encode(buffer.getvalue()).decode()

    her_before = requests.get(BASE + "/api/assets/avatar/xilian", timeout=20).content
    default_user = requests.get(BASE + "/api/assets/avatar/user", timeout=20).content

    # A 设置自己的头像
    assert post("/api/profile/avatar", {"image": png((10, 200, 10))}, token=token_a).json()["ok"]

    mine = requests.get(BASE + f"/api/assets/avatar/user?token={token_a}", timeout=20).content
    assert mine != default_user, "设置了头像但取到的还是默认图"

    # B 的头像不受影响（每人一份）
    other = requests.get(BASE + f"/api/assets/avatar/user?token={token_b}", timeout=20).content
    assert other == default_user, "B 不该看到 A 的头像"

    # 她的头像不可能被 API 改掉
    her_after = requests.get(BASE + "/api/assets/avatar/xilian", timeout=20).content
    assert her_before == her_after, "她的头像被改动了！"

    # 恢复默认
    requests.delete(BASE + "/api/profile/avatar", headers={"Authorization": f"Bearer {token_a}"}, timeout=20)
    restored = requests.get(BASE + f"/api/assets/avatar/user?token={token_a}", timeout=20).content
    assert restored == default_user, "恢复默认失败"


@check("涟漪签：一天一签（确定性）+ 可写进会话")
def _():
    token, _ = login("selftest-device-A")

    first = get("/api/fortune", token=token).json()
    assert first["ok"] is True, first
    assert "涟漪签" in first["text"], first

    second = get("/api/fortune", token=token).json()
    assert second["text"] == first["text"], "同一天抽到了不同的签（应为确定性）"

    # 别人也能抽（内容不保证不同，但必须成功）
    other_token, _ = login("selftest-device-B")
    assert get("/api/fortune", token=other_token).json()["ok"] is True

    # 带会话抽签 → 变成她的一条消息
    session_id = post("/api/sessions", {"title": "签用例"}, token=token).json()["session"]["id"]
    before = get(f"/api/sessions/{session_id}/messages", token=token).json()["total"]
    drawn = post("/api/fortune", {"session_id": session_id}, token=token).json()
    assert drawn["ok"] is True and drawn.get("message_id"), drawn

    after = get(f"/api/sessions/{session_id}/messages", token=token).json()
    assert after["total"] == before + 1, (before, after["total"])
    assert "涟漪签" in after["messages"][-1]["content"], after["messages"][-1]


@check("涟漪签：自己写的一句能进签池、能删")
def _():
    token, _ = login("selftest-device-A")
    line = "自检写的一句：愿涟漪常在"

    added = post("/api/fortune/blessings", {"text": line}, token=token).json()
    assert added["ok"] is True, added

    listed = get("/api/fortune/blessings", token=token).json()
    assert line in listed["items"], listed

    # 别人看不到我写的
    other_token, _ = login("selftest-device-B")
    other = get("/api/fortune/blessings", token=other_token).json()
    assert line not in other["items"], other

    # 抽签文本里不会再出现"谁写的"标注
    drawn = get("/api/fortune", token=token).json()
    assert "伙伴亲手写的" not in drawn["text"], drawn

    # 删掉，恢复干净
    removed = requests.delete(
        BASE + "/api/fortune/blessings",
        params={"text": line},
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    assert removed.status_code == 200, removed.text
    assert line not in get("/api/fortune/blessings", token=token).json()["items"]


@check("留言：开关 + 状态 + 关闭后不再生成")
def _():
    token, _ = login("selftest-device-A")

    status = get("/api/proactive", token=token).json()
    assert "enabled" in status and "would_send" in status, status

    # 关掉：check 必须立刻返回且不生成
    off = requests.put(
        BASE + "/api/proactive",
        json={"enabled": False},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=20,
    ).json()
    assert off["enabled"] is False, off

    result = post("/api/proactive/check", {}, token=token).json()
    assert result["sent"] is False and result["reason"] == "disabled", result

    # 打开：恢复默认
    on = requests.put(
        BASE + "/api/proactive",
        json={"enabled": True},
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=20,
    ).json()
    assert on["enabled"] is True, on
    assert get("/api/proactive", token=token).json()["enabled"] is True


@check("花圃与纪念日：种花 / 看花圃 / 记日子 / 删除")
def _():
    token, _ = login("selftest-device-A")

    options = get("/api/garden", token=token).json()["options"]
    assert len(options) == 6, options

    planted = post("/api/garden", {"mood": "tired", "note": "自检种的花"}, token=token).json()
    assert planted["ok"] and planted["name"] == "白睡莲", planted

    garden = get("/api/garden", token=token).json()
    assert garden["today"]["mood"] == "tired", garden["today"]
    assert garden["week"].get("tired") == 1, garden["week"]

    # 改成另一种 → 覆盖，仍然只有一朵
    post("/api/garden", {"mood": "happy"}, token=token)
    garden = get("/api/garden", token=token).json()
    assert garden["today"]["mood"] == "happy" and garden["total"] == 1, garden

    # 纪念日
    added = post("/api/milestones", {"title": "自检的纪念日", "repeat": "yearly"}, token=token).json()
    assert added["ok"] and added["id"], added
    listed = get("/api/milestones", token=token).json()["items"]
    assert any(x["title"] == "自检的纪念日" for x in listed), listed

    removed = requests.delete(
        BASE + f"/api/milestones/{added['id']}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    assert removed.status_code == 200, removed.text

    # 别人的花圃里没有我的花
    other_token, _ = login("selftest-device-B")
    other = get("/api/garden", token=other_token).json()
    assert other["today"] is None, other["today"]


@check("专注：开始 → 状态 → 结束 → 状态清空")
def _():
    token, _ = login("selftest-device-A")
    session_id = post("/api/sessions", {"title": "专注用例"}, token=token).json()["session"]["id"]

    started = post(
        "/api/focus", {"minutes": 25, "task": "自检用的专注", "session_id": session_id}, token=token
    ).json()
    assert started["ok"] and started["ends_at"], started
    assert started["remaining_sec"] == 25 * 60, started
    assert started.get("message_id"), "她的话应该也存进会话了"

    status = get("/api/focus", token=token).json()
    assert status["active"] is True and status["task"] == "自检用的专注", status
    assert 0 < status["remaining_sec"] <= 25 * 60, status

    # 结束（这里会提前结束，走的也是同一条路径）；session_id 用查询参数带上
    finished = post(f"/api/focus/finish?session_id={session_id}", {}, token=token).json()
    assert finished["ok"] is True, finished
    assert finished["count_today"] >= 1, finished
    assert finished.get("message_id"), "结束的话也应该存进会话"

    after = get("/api/focus", token=token).json()
    assert after["active"] is False, after

    # 没有进行中的时候再结束 → 400
    again = post("/api/focus/finish", {}, token=token)
    assert again.status_code == 400, again.status_code

    # 别人的专注互不影响
    other_token, _ = login("selftest-device-B")
    assert get("/api/focus", token=other_token).json()["active"] is False


@check("错误上报：能记录、有密钥才能看")
def _():
    # 上报不需要登录（可能还没登录就出错了）
    sent = post(
        "/api/report",
        {"kind": "request", "path": "/api/selftest", "message": "自检故意制造的错误", "device": "iPhone"},
        token=None,
    ).json()
    assert sent.get("ok") is True, sent

    # 没有密钥 → 403
    no_key = requests.get(BASE + "/api/reports", timeout=20)
    assert no_key.status_code in (403, 404), no_key.status_code

    # 密钥不对 → 403
    wrong = requests.get(BASE + "/api/reports", headers={"X-Admin-Key": "wrong"}, timeout=20)
    assert wrong.status_code == 403, wrong.status_code

    # 密钥正确 → 能看到刚才那条
    ok = requests.get(
        BASE + "/api/reports", headers={"X-Admin-Key": "selftest-admin-key"}, timeout=20
    ).json()
    assert ok["count"] >= 1, ok
    assert any("自检故意制造的错误" in item.get("message", "") for item in ok["items"]), ok["items"][-3:]


@check("网页试聊页可打开")
def _():
    page = requests.get(f"{BASE}/", timeout=30)
    assert page.status_code == 200 and "昔涟 API 试聊" in page.text, page.status_code
    assert "/api/chat" in page.text


# --------------------------------------------------------------------------
def main() -> int:
    _server.should_exit = True
    time.sleep(0.5)

    width = max(len(name) for name, _, _ in RESULTS)
    print("\n" + "=" * (width + 18))
    print("昔涟 API 离线自检报告")
    print("=" * (width + 18))
    failed = 0
    for name, status, detail in RESULTS:
        if status in ("FAIL", "ERROR"):
            failed += 1
        print(f"{status:5} | {name.ljust(width)} | {detail}")
    print("-" * (width + 18))
    print(
        f"共 {len(RESULTS)} 项；PASS {sum(1 for _, s, _ in RESULTS if s == 'PASS')}，"
        f"SKIP {sum(1 for _, s, _ in RESULTS if s == 'SKIP')}，FAIL/ERROR {failed}"
    )
    print(f"临时目录：{TMP}")
    shutil.rmtree(TMP, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
