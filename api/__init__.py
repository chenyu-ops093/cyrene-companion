"""后端 API 包（FastAPI）。

设计原则
- 只做「把已有能力暴露成 HTTP」：agent / 会话 / 记忆 / 总结 / TTS 全部复用现成模块。
- 桌面版（Streamlit）完全不受影响，两者共用同一个 sessions.db 与向量库，靠 owner 隔离。
- 所有接口都要求带令牌，令牌里带着 owner，服务端据此做多用户隔离。
"""

__all__ = ["main"]
