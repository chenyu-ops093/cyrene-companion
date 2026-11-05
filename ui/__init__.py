"""界面层：从 app.py 里拆出来的自包含 UI 函数。

拆的原则：**只搬不依赖 app.py 全局状态的块**。
依赖页面状态的（当前 session、PROCESS_START 之类）留在 app.py，不硬搬。
聊天主流程仍然在 app.py。
"""
