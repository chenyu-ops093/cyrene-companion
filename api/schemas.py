"""API 的请求/响应模型（pydantic）。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    code: str | None = Field(default=None, description="wx.login 拿到的 code（配置了小程序凭证时使用）")
    device_id: str | None = Field(default=None, description="自用/开发模式下的设备标识")


class LoginResponse(BaseModel):
    token: str
    owner: str
    expires_in: int
    mode: str


class SessionCreate(BaseModel):
    title: str | None = None


class SessionRename(BaseModel):
    title: str = Field(min_length=1, max_length=60)


class ChatRequest(BaseModel):
    text: str = Field(default="", max_length=4000, description="文字内容；只发图片时可以为空")
    session_id: str | None = None
    memory_scope: str | None = Field(default=None, description="shared（默认，跨会话）或 session（只在本会话）")
    stream: bool = Field(default=False, description="true 时返回 NDJSON 流")
    client_id: str | None = Field(
        default=None,
        max_length=64,
        description="这条消息的随机编号：同一条消息重发（例如超时重试）时带上它，服务端会复用上次的回复，不会重复落库",
    )
    image: str | None = Field(
        default=None,
        max_length=8_000_000,
        description="图片（data URL 或纯 base64）。带上它，她就能『看见』这张图",
    )


class ProfileAvatarRequest(BaseModel):
    """设置用户自己的头像（只能改自己的，改不了昔涟的）。"""

    image: str = Field(min_length=16, max_length=6_000_000, description="图片（data URL 或纯 base64）")


class FortuneRequest(BaseModel):
    """抽「涟漪签」。"""

    session_id: str | None = Field(default=None, description="给了会话就把这支签作为她的消息存进去（聊天里能看到）")
    save: bool = Field(default=True, description="是否写进会话历史（默认写）")


class BlessingRequest(BaseModel):
    """伙伴自己写一句，加进自己的签池。"""

    text: str = Field(min_length=1, max_length=120, description="写下的那一句（服务端会去掉多余空白）")


class ProactiveSettings(BaseModel):
    """「她会主动给你留言」的开关。"""

    enabled: bool = Field(description="true 打开，false 关闭（默认打开）")


class MoodRequest(BaseModel):
    """种一朵情绪花。"""

    mood: str = Field(min_length=1, max_length=32, description="happy/sad/tired/lost/calm/hope")
    note: str | None = Field(default=None, max_length=200, description="可写一句备注")
    day: str | None = Field(default=None, max_length=16, description="默认今天（YYYY-MM-DD）")


class MilestoneRequest(BaseModel):
    """记一个纪念日。"""

    title: str = Field(min_length=1, max_length=80, description="例如：第一次跑通代码")
    day: str | None = Field(default=None, max_length=16, description="默认今天（YYYY-MM-DD）")
    repeat: str = Field(default="none", description="none / monthly / yearly")


class FocusRequest(BaseModel):
    """开始一段专注（轻量番茄钟）。"""

    minutes: int = Field(default=25, ge=5, le=180, description="专注多少分钟，默认 25")
    task: str | None = Field(default=None, max_length=80, description="这一轮要做什么（可留空）")
    session_id: str | None = Field(default=None, description="给了会话就把她的话也存进聊天")


class ErrorReport(BaseModel):
    """客户端错误上报（只记错误本身，不记聊天内容）。"""

    kind: str = Field(default="error", max_length=32, description="哪一类：request / stream / cloud / app")
    path: str = Field(default="", max_length=200, description="出错的接口路径")
    message: str = Field(default="", max_length=500, description="错误文字")
    detail: str | None = Field(default=None, max_length=2000, description="补充信息（可留空）")
    device: str | None = Field(default=None, max_length=64, description="设备型号（可留空）")


class TtsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    save: bool = Field(default=True, description="是否落盘缓存（默认是）")


class MemoryProbe(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    session_id: str | None = None
    memory_scope: str | None = None
