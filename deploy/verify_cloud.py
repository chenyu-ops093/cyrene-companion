"""部署后的一键体检：给你云上的域名做全套检查。

用法：
    python deploy/verify_cloud.py https://你的域名
    python deploy/verify_cloud.py https://你的域名 --chat      # 额外真跑一轮对话（花一次模型调用）

检查项：健康检查 / 主页 / 贴纸与头像 / 登录 / 会话 / 记忆开关 / PWA / 静态资源
不改动任何数据，测试用的会话最后会删掉。
"""

from __future__ import annotations

import argparse
import sys

import requests


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base", help="云上地址，例如 https://xxx.sh.run.tcloudbase.com")
    parser.add_argument("--chat", action="store_true", help="额外真跑一轮对话（会消耗一次模型调用）")
    parser.add_argument("--keep", action="store_true", help="保留测试会话（用来验证重启后数据是否还在）")
    parser.add_argument("--device", default="cloud-verify", help="测试用的设备号")
    args = parser.parse_args()

    base = args.base.rstrip("/")
    ok = True

    def report(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        print(f"   {'✅' if passed else '❌'} {name}" + (f"    {detail}" if detail else ""))

    print(f"目标：{base}\n")

    # ---------- 1. 健康检查 ----------
    print("① 是不是我们的服务")
    try:
        resp = requests.get(base + "/api/health", timeout=20)
    except Exception as exc:
        report("健康检查", False, f"{type(exc).__name__}: {exc}")
        print("\n⚠️ 连不上，或者域名填错了。")
        return 1

    if resp.status_code != 200:
        report("健康检查", False, f"HTTP {resp.status_code}（还是模板？我们的接口会返回 JSON）")
        print("\n⚠️ 看起来代码包还没部署上去，或者路径不对。")
        return 1

    health = resp.json()
    report("健康检查", health.get("ok") is True, f"model={health.get('model')}")
    report("长期记忆已关闭（云端推荐）", health.get("long_term_memory") is False,
           f"long_term_memory={health.get('long_term_memory')}")
    print(f"      微信登录配置：{'已配置 ✅' if health.get('wechat_configured') else '未配置（可稍后填 AppSecret）'}")

    # ---------- 2. 主页与 PWA ----------
    print("\n② 网页与 PWA")
    page = requests.get(base + "/", timeout=20)
    report("聊天页可打开", page.status_code == 200 and "昔涟 API 试聊" in page.text, f"{len(page.content)} 字节")
    report("不是模板页面", "Flask" not in page.text[:400])
    report("PWA 清单", requests.get(base + "/manifest.webmanifest", timeout=20).status_code == 200)
    report("离线脚本", requests.get(base + "/sw.js", timeout=20).status_code == 200)

    # ---------- 3. 登录 ----------
    print("\n③ 登录与会话")
    login = requests.post(base + "/api/login", json={"device_id": args.device}, timeout=20)
    report("登录换令牌", login.status_code == 200, "")
    if login.status_code != 200:
        print("      返回：", login.text[:200])
        return 1
    token = login.json()["token"]
    owner = login.json()["owner"]
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    print(f"      owner = {owner}")

    report("未带令牌被拒绝（401）", requests.get(base + "/api/sessions", timeout=20).status_code == 401)

    sessions = requests.get(base + "/api/sessions", headers=auth, timeout=20).json()
    session_id = sessions.get("created") or (sessions["sessions"][0]["id"] if sessions["sessions"] else None)
    report("会话列表 / 自动建会话", bool(session_id), f"会话 {len(sessions['sessions'])} 个")

    # ---------- 4. 贴纸 / 头像 ----------
    print("\n④ 静态资源")
    stickers = requests.get(base + "/api/assets/stickers", headers=auth, timeout=20).json()
    report("贴纸清单", stickers.get("count", 0) >= 10, f"{stickers.get('count')} 个")
    if stickers.get("stickers"):
        url = stickers["stickers"][0]["url"]
        img = requests.get(url, timeout=30)
        report("贴纸图片可下载", img.status_code == 200, f"{url.rsplit('/', 1)[-1]} {len(img.content) // 1024}KB")
    avatar = requests.get(base + "/api/assets/avatar/xilian", timeout=30)
    report("她的头像可下载", avatar.status_code == 200, f"{len(avatar.content) // 1024}KB")
    report("头像越界防护（404）",
           requests.get(base + "/api/assets/avatar/../.env", timeout=20).status_code == 404)

    # ---------- 5. 记忆开关 ----------
    print("\n⑤ 记忆与轨迹")
    stats = requests.get(base + f"/api/memory/stats?session_id={session_id}", headers=auth, timeout=20).json()
    report("记忆统计接口", "sessions" in stats, f"会话 {stats.get('sessions')} · 长期记忆 {'开' if stats.get('long_term_memory') else '关'}")
    trace = requests.get(base + f"/api/sessions/{session_id}/trace", headers=auth, timeout=20)
    report("轨迹接口", trace.status_code == 200, f"{trace.json().get('count', 0)} 条事件")

    # ---------- 6. 可选：真跑一轮 ----------
    if args.chat:
        print("\n⑥ 真跑一轮对话（会花一次模型调用）")
        chat = requests.post(base + "/api/chat", json={"text": "你好呀，能听到人家说话吗？"},
                             headers=auth, timeout=180).json()
        text = (chat.get("text") or "").replace("\n", " ")
        report("对话完成", chat.get("type") == "done" and bool(text), f"{chat.get('elapsed_ms')}ms")
        print("      她的回答：", text[:80])

    # ---------- 清理 ----------
    print("\n⑦ 清理测试数据")
    if args.keep:
        print(f"      按 --keep 要求保留会话：{session_id}")
        print("      （重启一次云托管服务，再打开它——消息还在就说明存储卷生效了）")
    elif session_id:
        requests.delete(base + f"/api/sessions/{session_id}", headers=auth, timeout=20)
        print("      已删除测试会话")

    print("\n" + "=" * 56)
    print("全部通过 ✅ 云端部署可用" if ok else "有项目未通过 ❌ 见上面标红项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
