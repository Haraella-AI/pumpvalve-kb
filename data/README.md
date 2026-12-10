# data/ —— 构建产物（不进版本库）

由 `pipeline/` 生成，`.gitignore` 已忽略 `data/index/*` 下的产物，**只保留本说明与 `data/index/.gitkeep`**（让 Docker 的空目录 COPY 不会失败）。
换机器或新克隆后这里为空是正常的，重跑 pipeline 即可恢复。

| 子目录 | 内容 | 重建方式 |
|---|---|---|
| `index/<slug>/` | `bm25.pkl`、`embeddings.npy`、`index_meta.json` | `python -m pipeline.run --stages index`（加 `--bm25-only` 只建词法索引） |
| `models/<name>/` | 向量模型（bge-m3，约 2.1 GB，不含 ONNX） | 首次使用时由 HF 下载，或从别处拷入 |
| `release/` | 预留：版本化数据包 + manifest | 生成脚本尚未实现 |
| `work/` | MinerU 中间件、uv 缓存、调试输出 | 一次性，可随时删 |

## 模型为什么放在 data/models/

`index_meta.json` 里只记模型 ID（`BAAI/bge-m3`），不记路径——同一份索引在 Windows、
Linux、容器里都能用。运行时按这个顺序找模型：

1. `PUMP_KB_MODEL` 环境变量（显式指定，最高优先级）；
2. `data/models/<name>/` 本地缓存（有就用，不联网）；
3. 都没有 → 交给 HuggingFace 下载到 `HF_HOME`。

所以把 bge-m3 放在 `data/models/bge-m3/`，离线也能跑；删掉它，下次检索会重新下载。
这一目录已被 `.gitignore` 与 `.dockerignore` 排除（2 GB 不该进 git，也不该进构建上下文）。

## kb_version 是怎么算的

服务每次 `calculate` / `lookup_table` 都回传 `kb_version`，形如 `2.2.0+d-1a2b3c4d5e`：

- 前半是服务/代码版本（`server/common/version.py` 的 `SERVICE_VERSION`）；
- 后半是**数据内容哈希**：`book.yaml`、`pages.jsonl`、`chunks.jsonl`、`sections.jsonl`、
  `figures.jsonl`、`compute/<slug>/tables.json`、`table_checks.json` 与 `compute/<slug>/formulas/**/*.py`
  的内容 SHA-256 前 10 位。

用内容哈希而不是时间戳，是因为同样的数据在任何机器上都会算出同一个值——这样才能拿来比对。
同一进程内只算一次（约 25 ms），之后走缓存。

`data/index/<slug>/manifest.json` 若存在且含 `data_version`，优先采用它（发布包可以钉一个可读版本号），
不存在就现算。manifest 目前还没有生成脚本，`release/` 是空的。

## 为什么值得保留这个字段

本机部署时，A 重装了数据、B 没装，两人问同一个问题，回答都带页码，数字却不同。
没有 `kb_version`，这种漂移无法被发现，也不会报错——它比服务器宕机更隐蔽。
