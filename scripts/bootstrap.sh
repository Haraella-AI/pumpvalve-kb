#!/usr/bin/env bash
# 安装 pumpvalve-kb 的 Python 环境（.venv）。Linux / macOS 用；Windows 用 bootstrap.ps1。
#
#   bash scripts/bootstrap.sh              # light：检索(BM25)+计算+MCP，约 80 MB
#   bash scripts/bootstrap.sh full         # + bge-m3 语义检索，约 3 GB
#   bash scripts/bootstrap.sh pipeline     # 建库依赖（lxml / pypdf / Pillow）
#   bash scripts/bootstrap.sh dev          # full + pipeline
#
# 环境变量：PYTHON=/path/to/python3  强制指定解释器
#           UV_CACHE_DIR=...         自定义 uv 缓存（CI / 受控环境）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TIER="${1:-light}"
VENV="$ROOT/.venv"
VPY="$VENV/bin/python"
REQ="$ROOT/requirements/$TIER.txt"

fail() { echo "[x] $*" >&2; exit 1; }

[ -f "$REQ" ] || fail "缺少依赖清单 $REQ"

UV=""
if command -v uv >/dev/null 2>&1; then UV="$(command -v uv)"; fi

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
  done
fi

if [ -n "$PY" ]; then
  "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' \
    || fail "需要 Python >= 3.10（当前 $("$PY" -V 2>&1)）"
elif [ -z "$UV" ]; then
  fail "找不到 python3，也没有 uv。装 Python 3.10+，或用 PYTHON=... 指定。"
fi

if [ ! -x "$VPY" ]; then
  if [ -n "$UV" ]; then
    if [ -n "$PY" ]; then
      echo "创建虚拟环境：$VENV（$PY）"
      "$UV" venv --python "$PY" "$VENV"
    else
      echo "本机没有可用 Python，由 uv 下载托管的 CPython 3.12"
      "$UV" venv --python 3.12 "$VENV"
    fi
  else
    echo "创建虚拟环境：$VENV（$PY）"
    "$PY" -m venv "$VENV"
  fi
fi
[ -x "$VPY" ] || fail "创建虚拟环境失败"

"$VPY" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' \
  || fail "虚拟环境 Python 版本过低（$("$VPY" -V 2>&1)）"

echo "安装 $TIER 依赖（$REQ）"
if [ -n "$UV" ]; then
  TORCH_ARGS=()
  case "$TIER" in full|dev) TORCH_ARGS=(--torch-backend cpu);; esac
  "$UV" pip install --python "$VPY" -r "$REQ" "${TORCH_ARGS[@]}"
else
  "$VPY" -m pip install --upgrade pip --quiet
  # --extra-index-url 不改变 pip 的择优规则，full/dev 仍可能装上 PyPI 的 CUDA 版；
  # 与 Dockerfile 一样先把 CPU torch 单独装好，再装其余依赖。
  case "$TIER" in
    full|dev)
      TORCH_VER="$(sed -n 's/^torch==//p' "$ROOT/requirements/full.txt" | head -n 1)"
      if [ -n "$TORCH_VER" ]; then
        "$VPY" -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==$TORCH_VER" \
          || echo "!! CPU 轮子不可用，回退 PyPI（会带 CUDA 依赖）"
      fi
      ;;
  esac
  "$VPY" -m pip install -r "$REQ"
fi

cat > "$VENV/bootstrap.json" <<JSON
{
  "tier": "$TIER",
  "created": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "uv": "${UV:-}",
  "requirements": "requirements/$TIER.txt"
}
JSON

# ---- 索引：data/index 是构建产物，不进版本库；clone 下来的仓库里没有它 ----
# 不建的话服务能起来，但第一次检索就抛“缺索引”。BM25 用 CPU、约 4 秒，轻装也必须建。
if ! ls "$ROOT"/data/index/bm25.pkl >/dev/null 2>&1 \
   && ! ls "$ROOT"/data/index/*/bm25.pkl >/dev/null 2>&1 \
   && ls "$ROOT"/books/*/chunks/chunks.jsonl >/dev/null 2>&1; then
  echo "未找到索引，先建词法索引（BM25，约 4 秒）…"
  ( cd "$ROOT" && "$VPY" -m pipeline.run --stages index --bm25-only ) || fail "建索引失败"
  case "$TIER" in
    full|dev) echo "提示：全装还要建向量索引：$VPY -m pipeline.run --stages index";;
  esac
fi

echo
"$VPY" "$ROOT/scripts/check_env.py"

echo
echo "解释器：$VPY"
case "$TIER" in
  light) echo "下一步：python -m server.pump.server --check";;
  full)  echo "下一步：python -m server.pump.server --check（首次检索会加载 bge-m3）";;
  pipeline) echo "下一步：python -m pipeline.run --list（MinerU 另行安装）";;
  dev) echo "下一步：python tests/test_compute.py";;
esac
