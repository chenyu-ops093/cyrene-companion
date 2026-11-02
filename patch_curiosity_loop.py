"""修 curiosity_loop：睡眠/唤醒后能补上，不再死等一小时（幂等）。"""

from __future__ import annotations

from pathlib import Path

BASE = Path(__file__).resolve().parent
FILE = BASE / "launcher" / "tray.pyw"

OLD = '''    # ---- 她自己逛：每天最多分享 2 篇（10:00~22:00 之间每小时看一次） ----
    def curiosity_loop() -> None:
        try:
            import curiosity
        except Exception as exc:
            log(f"逛一逛不可用（跳过）：{exc}")
            return
        while True:
            time.sleep(3600)
            try:
                hour = time.localtime().tm_hour
                if not (10 <= hour <= 22):
                    continue
                result = curiosity.explore(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("ok"):
                    log(f"她分享了：《{(result.get('item') or {}).get('title')}》")
                else:
                    log(f"这次没分享：{result.get('skipped')}")
            except Exception as exc:
                log(f"逛一逛异常（忽略）：{exc}")'''

NEW = '''    # ---- 她自己逛：每 5 分钟看一眼，每小时最多真正逛一次（睡眠/唤醒也能补上） ----
    def curiosity_loop() -> None:
        try:
            import curiosity
        except Exception as exc:
            log(f"逛一逛不可用（跳过）：{exc}")
            return
        last_slot = None
        while True:
            time.sleep(300)          # 5 分钟一醒：笔记本睡眠不会错过整点
            try:
                now = time.localtime()
                hour = now.tm_hour
                slot = f"{now.tm_year}{now.tm_mon:02d}{now.tm_mday:02d}-{hour:02d}"
                if not (10 <= hour <= 22):
                    last_slot = None   # 出了时间窗就重置，第二天照常
                    continue
                if slot == last_slot:
                    continue
                last_slot = slot
                result = curiosity.explore(notify=lambda text: icon.notify(text, "昔涟"))
                if result.get("ok"):
                    log(f"她分享了：《{(result.get('item') or {}).get('title')}》")
                elif result.get("skipped") in (None, "disabled"):
                    log(f"逛一逛跳过：{result.get('skipped')}")
                else:
                    log(f"这次没分享：{result.get('skipped')}")
            except Exception as exc:
                log(f"逛一逛异常（忽略）：{exc}")'''


def main() -> int:
    t = FILE.read_text(encoding="utf-8")
    if "last_slot" in t:
        print("   已经修过，跳过")
        return 0
    assert OLD in t, "找不到旧的 curiosity_loop"
    FILE.write_text(t.replace(OLD, NEW, 1), encoding="utf-8")
    print("   已改成 5 分钟检查 / 每小时最多一次（睡眠后可补）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
