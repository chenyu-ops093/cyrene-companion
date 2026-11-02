# 昔涟 · 云端部署镜像（微信云托管 / 任意容器平台）
#
# 特点：
# 1. 只装接口层需要的依赖（没有 streamlit、没有 chromadb）→ 镜像小、启动快
# 2. 默认关闭「长期记忆」（XILIAN_LONG_TERM_MEMORY=0）→ 不需要下载嵌入模型
# 3. 数据写在 /data（挂持久化卷即可长期保存；不挂也不会崩，只是重启会清空会话）

FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai

WORKDIR /app

# 先装依赖，利用缓存
COPY requirements-api.txt ./requirements-api.txt
RUN pip install --no-cache-dir -r requirements-api.txt

# 再拷贝项目代码
COPY . .

# —— 运行时配置（可在云托管控制台用环境变量覆盖）——
ENV XILIAN_LONG_TERM_MEMORY=0 \
    XILIAN_SESSION_DB=/data/sessions.db \
    XILIAN_TRACE_FILE=/data/trace.jsonl \
    XILIAN_STATIC_DIR=/data/static_api \
    XILIAN_UPLOAD_DIR=/data/static_api/uploads \
    XILIAN_AVATAR_DIR=/data/static_api/avatars \
    XILIAN_BLESSINGS_FILE=/data/user_blessings.json \
    XILIAN_REPORTS_FILE=/data/reports.jsonl

RUN mkdir -p /data /app/data

EXPOSE 80

# 云端一般要求监听 80；--proxy-headers 让返回的贴纸/语音地址是 https 的绝对地址
CMD ["python", "-m", "uvicorn", "api.main:app", \
     "--host", "0.0.0.0", "--port", "80", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
