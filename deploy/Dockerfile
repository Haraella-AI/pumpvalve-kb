# 服务器镜像：默认全装（向量 + BM25）。
# 建库依赖（MinerU / lxml / pypdf）不进来——它们在 GPU 工作站上跑。
#
#   docker build --build-arg TIER=light ...   # 只要 BM25 时用这个
FROM python:3.12-slim

ARG TIER=full

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONIOENCODING=utf-8 \
    HF_HOME=/models

WORKDIR /app

# torch / scipy 在 slim 镜像里依赖 libgomp，缺了会在 import 时炸
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/ ./requirements/

# torch 单独走 CPU 索引：PyPI 的 Linux 轮子带 CUDA，会多拉 2.5 GB 且服务器用不上。
# 装完 torch 之后 -r full.txt 会看到版本已满足，不会重复安装。
# CPU 索引偶有缺版本的情况，回退 PyPI（会带 CUDA 依赖，仅作兜底）。
RUN if [ "$TIER" = "full" ] || [ "$TIER" = "dev" ]; then \
        pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
        || (echo "!! CPU 轮子不可用，回退 PyPI（镜像会大 2.5 GB）" && pip install torch==2.15.0); \
    fi \
    && pip install -r "requirements/${TIER}.txt"

# 代码 + 语料 + 索引。原书 PDF（books/*/source）由 .dockerignore 排除。
COPY server ./server
COPY compute ./compute
COPY books ./books
COPY data/index ./data/index

EXPOSE 8848

# 模型不在镜像里：全装首次检索时下载到 /models 卷（或提前用 fetch 命令预热）。
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8848/healthz', timeout=3).status==200 else 1)"

# token 由环境变量 PUMP_KB_TOKEN 注入；监听 0.0.0.0 时若 token 为空或过弱，
# 进程会直接拒绝启动（fail closed，见 server.py 的 main）。
CMD ["python", "-m", "server.pump.server", "--http", "--host", "0.0.0.0", "--port", "8848"]
