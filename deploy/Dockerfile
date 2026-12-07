# 服务器镜像：只装在线服务所需（轻装），不含 pipeline / GPU 依赖。
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONIOENCODING=utf-8

WORKDIR /app

COPY requirements/light.txt ./requirements/light.txt
RUN pip install -r requirements/light.txt

# 代码 + 语料 + 索引。原书 PDF（books/*/source）由 .dockerignore 排除。
COPY server ./server
COPY compute ./compute
COPY books ./books
COPY data/index ./data/index

EXPOSE 8848

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8848/healthz', timeout=3).status==200 else 1)"

# token 由环境变量 PUMP_KB_TOKEN 注入；未设置时服务拒绝非本机监听（见 server.py）
CMD ["python", "-m", "server.pump.server", "--http", "--host", "0.0.0.0", "--port", "8848"]
