"""测试包的全局隔离：不把测试 owner 写进真实的关系状态。"""

import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault(
    "XILIAN_RELATIONSHIP_STATE",
    str(_ROOT / "test_sandbox_db" / "_relationship_test.json"),
)
os.environ.setdefault(
    "XILIAN_TURN_STATE",
    str(_ROOT / "test_sandbox_db" / "_turn_state_test.jsonl"),
)
# 单元测试/发布门不该为了「注入去重」去下载 fastembed 模型
os.environ.setdefault("XILIAN_NO_EMBED", "1")
