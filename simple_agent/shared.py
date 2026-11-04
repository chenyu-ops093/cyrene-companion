"""拆文件拆出来的共用小件：不属于任何一边，两边都要。**

这里有且只有两样东西，**不要在别处另建一份**：
  * `_OWNER_VAR` —— 这一轮是谁在说话（contextvars，多线程不串人）。
    工具（抽签/专注）要读它，react 循环要 set 它。两边必须用**同一个对象**，
    否则 set 了也读不到。
  * `_NO_WRITE` —— 环境变量 XILIAN_NO_WRITE 的开关（只读不写模式）。
"""
from __future__ import annotations

import contextvars
import os

# 当前这一轮是谁在说话（工具里要用到 owner，比如"按人抽签"）。
# 用 contextvars 而不是全局变量：多线程/多请求同时跑也不会串人。
_OWNER_VAR: contextvars.ContextVar[str] = contextvars.ContextVar("xilian_owner", default="local")

_NO_WRITE = (os.environ.get("XILIAN_NO_WRITE", "") or "") in ("1", "true", "on")
