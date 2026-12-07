# pumpvalve-kb

泵阀设计知识库。把专业书（当前为《现代泵理论与设计》）变成 **可检索、可计算、可判据** 的工程底座，通过 MCP 服务供 DSH 调用。

本仓库是 **monorepo、三层一数据**：

| 层 | 目录 | 跑在哪 | 什么时候动 |
|---|---|---|---|
| 建库 | `pipeline/` | GPU 工作站 | 加书、换解析器、重建索引 |
| 知识资产 | `books/` `compute/` | 随仓库走 | 校订公式、核表、裁图 |
| 在线服务 | `server/` `deploy/` | 服务器（Linux） | 加工具、改部署 |
| 客户端 | `plugin/` | 每台本机（DSH） | 换服务器地址、换 token |
| 产物 | `data/` | 服务器本地 | 每次构建生成，不进版本库 |

分层的理由是这三件事的**依赖体积差一个数量级**（pipeline 要 MinerU + torch，server 只要 numpy）、**生命周期不同**（加一本书只跑 pipeline，服务端一行不改）、**机器不同**（建库在家用 GPU 机器，服务在 ECS）。按“服务 vs 插件”两刀切会把 GPU 依赖塞进只读服务器。

## 部署形态

```
本机 DSH ──HTTPS + Bearer──▶ 服务器：Caddy :443 → pump-kb :8848 ──▶ books/ compute/ data/index/
```

- **服务器**放全部语料、索引与计算资产，常驻一个只读 MCP 服务；
- **本机**只装一个 DSH 插件，不装 Python、不存语料；
- 改服务端代码重启容器即可，客户端不受影响。

好处不只是省机器：语料与索引只有一份，不会出现“甲和乙都带页码、数字却不同”的版本漂移。

## 快速开始

**服务器**（Docker 最省事）：

```bash
cd deploy && cp .env.example .env     # 填 PUMP_KB_TOKEN
docker compose up -d --build
curl -s http://127.0.0.1:8848/healthz
```

不用 Docker 就看 [deploy/README.md](deploy/README.md) 的 systemd 路径。两者都只装轻装依赖。

**本机**：装 `plugin/` 的 bundle，填 `url` 与 token，不需要 Python。

**开发机**（改代码、跑测试、重建索引）才需要完整环境：

```powershell
# Windows
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1              # 轻装 ~80 MB
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Tier full   # + 语义检索 ~3 GB

# Linux / macOS
bash scripts/bootstrap.sh          # light / full / pipeline / dev
```

装完自动自检；之后可随时单独跑：

```powershell
.\.venv\Scripts\python.exe scripts\check_env.py            # 依赖 + 语料 + 索引 + 资产
.\.venv\Scripts\python.exe -m server.pump.server --check   # 服务能不能起来
```

| 档位 | 内容 | 体积 | 够干什么 |
|---|---|---|---|
| `light` | mcp / numpy / jieba / rank_bm25 / pyyaml | ~80 MB | 全部 `calculate` / `lookup_table`，检索走 BM25 |
| `full` | + torch(CPU) / sentence-transformers | ~3 GB | 加语义检索（召回 100%，排序更靠前） |
| `pipeline` | + lxml / pypdf / Pillow | ~30 MB | 跑建库脚本（MinerU 另行安装） |
| `dev` | full + pipeline | ~3 GB | 跑测试、重建索引、改公式与表 |

没有 uv 就用 `python -m venv`；本机没有可用 Python 但有 uv 时，由 uv 下载托管的 CPython。
数据不受档位影响：`data/index/` 与 `books/` 是仓库内容，装哪一档都能读。

全装首次检索会加载 bge-m3（约 2.2 GB）。模型默认按 `index_meta.json` 的路径找，
找不到就交给 Hugging Face 缓存；也可用 `PUMP_KB_MODEL=/path/to/model` 指到本地目录。

## 目录结构

```
pumpvalve-kb/
├── books/                        # 语料：一本书一个目录
│   ├── README.md                 # book.yaml 契约（slug / domains / applies_to）
│   └── modern-pump-design/       # 《现代泵理论与设计》关醒凡
│       ├── book.yaml             # 书目元数据（书名、版次、页数、来源、学科标签）
│       ├── source/               # 原书 PDF / 扫描件（不进 git）
│       ├── pages/                # 逐页解析结果 pages.jsonl
│       ├── sections/             # 章节树 sections.jsonl、chapters.txt
│       ├── chunks/               # 检索块 chunks.jsonl（父子块）
│       ├── figures/              # 按坐标裁出的插图 PNG + figures.jsonl
│       └── tables/               # 该书表格原始抽取 tables_raw.json
├── pipeline/                     # 离线建库（GPU 工作站跑，服务器不装）
│   ├── parse/                    # PDF → 页图 + 文本层（MinerU）
│   ├── struct/                   # 章节切分、父子块切分
│   ├── index/                    # 向量 + BM25 建索引
│   ├── figures/                  # 插图定位与裁剪
│   ├── tables/                   # 表格抽取与结构识别
│   └── qa/                       # 质量闸门：覆盖率、公式/表审计、召回评测
├── compute/                      # 跨书复用的“可执行知识”（纯 Python）
│   ├── formulas/                 # 公式库，按章分片 + 注册表
│   ├── tables/                   # 系数表 JSON + 三种查询器
│   └── criteria/                 # 判据：查表＋比较＋给结论
├── server/                       # 在线 MCP 服务（只读查询，不建库）
│   ├── common/                   # 数据加载、分词、版本、健康检查
│   ├── pump/                     # mcp__pump__：检索 + 计算 + 判据
│   └── valve/                    # mcp__valve__：预留，阀门与选型
├── plugin/                       # DSH 插件 bundle（package.json + cordis.patch.yml）
├── deploy/                       # 服务器部署：镜像、compose、反代、鉴权
├── data/                         # 构建产物与发布包（不进 git）
│   ├── index/                    # embeddings.npy、bm25.pkl
│   ├── release/                  # 版本化数据包 + manifest
│   └── work/                     # 中间产物、调试输出
├── docs/                         # 设计、规范、报告、ADR
├── scripts/                      # bootstrap / build / verify / release
└── tests/                        # 契约测试与端到端
```

## 每个目录放什么

### `books/` —— 语料层

一本书一个目录，**只放与这本书绑定、且可追溯到页码的东西**。加第二本书是新增目录，不改代码。

| 子目录 | 放什么 | 典型文件 |
|---|---|---|
| `source/` | 原始 PDF、扫描件、来源说明。体积大且有版权，**不进 git** | `现代泵理论与设计.pdf` |
| `pages/` | 逐页解析结果：页码、正文、页图、章节归属 | `pages.jsonl`（859 行） |
| `sections/` | 章节/小节树，回答里“第X章 X.X，第P页”靠它定位 | `sections.jsonl`、`chapters.txt` |
| `chunks/` | 检索块：父块 + 原子单元，带页码、图号、块 ID | `chunks.jsonl`（约 1,850 块） |
| `figures/` | 从整页扫描图按坐标裁出的插图 | 1,249 张 PNG + `figures.jsonl` |
| `tables/` | 该书的表格原始抽取，未经人工核对 | `tables_raw.json` |

**不放**：索引文件（`embeddings.npy` 等，属于 `data/`）、解析脚本（属于 `pipeline/`）、人工核过的系数表（属于 `compute/tables/`）。

### `pipeline/` —— 建库层

离线跑一次，产出写回 `books/` 与 `data/`。按阶段分目录，每个目录一个可独立重跑的入口。

| 子目录 | 放什么 |
|---|---|
| `parse/` | PDF 解析、页图渲染、文本层提取（MinerU / pypdfium2） |
| `struct/` | 章节识别、父子块切分、块 ID 与元数据绑定 |
| `index/` | 向量化（bge-m3）、BM25 建库、RRF 配置 |
| `figures/` | 图号识别、裁图坐标、图与正文的关联 |
| `tables/` | 表格区域检测、结构还原、与 `compute/tables/` 的对账 |
| `qa/` | 质量闸门：解析覆盖率、公式断言审计、表断言审计、召回评测 |

**不放**：任何在线请求路径上的代码。服务器不需要、也不应该装 MinerU 与 GPU 版 torch。

### `compute/` —— 知识资产层

这是整套东西里最贵的部分，也是唯一“人手核过”的部分。纯 Python + JSON，不依赖网络与模型，可被任何上层直接 import。

| 子目录 | 放什么 |
|---|---|
| `formulas/` | 公式函数，按章分片，统一注册表；每条带页码、单位、原式、断言 |
| `tables/` | 54 张系数表的 JSON 数据与查询器（区间 / 插值 / 精确三种表型） |
| `criteria/` | 判据函数：`seal_pv_check`、`shaft_safety_check` 这类“查表＋比较＋一句话结论” |

**约定**：`compute/` 不读文件、不查库，数据由调用方注入——这样它能被 server、pipeline、测试三处复用，也方便单测。

### `server/` —— 服务层

只做“加载数据 + 暴露工具”，不做建库。按领域分服务，互不干扰。

| 子目录 | 放什么 |
|---|---|
| `common/` | 数据加载、分词、`kb_version` 计算、健康检查、启动预检 |
| `pump/` | MCP 入口 `server.py`、检索 `search.py`、工具定义；命名空间 `mcp__pump__*` |
| `valve/` | 阀门与选型的服务，命名空间 `mcp__valve__*`（当前留空） |

**不放**：建库脚本、原始 PDF、大模型权重。

### `plugin/` —— DSH 侧

DSH 插件 bundle：`package.json`、`cordis.patch.yml`、README。约 50 行，负责把 MCP 服务接进 DSH（当前 stdio，服务器形态改 streamable-http）。不单独开仓库——版本要和服务端联动。

### `deploy/`

服务器部署物：`Dockerfile`、`docker-compose.yml`、反向代理与鉴权配置、`systemd` 单元、`.env.example`。这里只放“怎么跑起来”，不放业务代码。

### `data/` —— 产物层（不进 git）

| 子目录 | 放什么 | 为什么不在版本库 |
|---|---|---|
| `index/` | `embeddings.npy`、`bm25.pkl` | 二进制不可 diff，脚本几分钟可重建 |
| `release/` | `pumpvalve-kb-data-YYYY.MM.DD.zip` + `manifest.json` | 发布物，按版本分发 |
| `work/` | 解析中间件、调试输出、临时截图 | 一次性 |

**进 git 的只有**：文本语料、插图、核过的公式与表。**不进**：索引、模型权重、PDF 原件。

### `docs/`

给人读的：架构决策（ADR）、原子块规范、核表作业规范、公式脚本化规范、检索评测报告、MCP 接入说明、部署手册。

### `scripts/`

入口脚本，不放业务逻辑：`bootstrap.ps1` / `bootstrap.sh`（分 `--light` / `--full` 装依赖）、`build_kb.py`（串起 pipeline）、`verify_all.py`（跑全部自检）、`release_data.py`（打数据包）。

### `tests/`

代码级验证，与 `pipeline/qa/` 的区别是：`qa/` 审**数据**（跑一次全量），`tests/` 审**代码**（每次提交都跑）。含公式断言、表断言、工具 schema 契约、检索回归集。

## 命名与版本约定

- **目录名用 ASCII**：`books/modern-pump-design/`，中文书名写在 `book.yaml` 的 `title` 字段。理由是服务器、打包、日志三处都不必处理中文路径编码。
- **服务名与仓库名解耦**：仓库叫 `pumpvalve-kb`，服务叫 `pump` / `valve`。`mcp__pump__*` 已写进 DSH 配置，不随仓库改名。
- **学科标签**：`book.yaml` 的 `domains`（内容属哪门学科）与 `applies_to`（哪个服务默认能用）决定检索范围，`search_book(scope=...)` 可按学科收窄。加书时这两个字段必填，缺了直接启动报错——不允许靠目录名猜。
- **数据版本**：`data/release/` 的包名带日期，`server` 启动时读 `manifest.json` 算出 `kb_version`，每次 `calculate` / `lookup_table` 回传。没有它，本机部署会出现“同事 A 和新同事 B 答案不同却都带页码”。

## 当前状态

- [x] 目录骨架
- [x] 语料迁入：`kb/` → `books/`（859 页 / 1,851 块 / 1,249 图）+ `data/index/`
- [x] 代码迁入：`pump-kb/` → `server/` + `compute/`，路径收口到 `server/common/paths.py`
- [x] 迁移后全量自检：54 表 256 条、94 公式 159 条、7 工具 stdio 端到端，全过
- [x] 多书字段：`book.yaml` 的 `domains` / `applies_to` + `search_book(scope)` + 跨书 RRF
- [x] `pipeline/` 迁入：parse / struct / index / figures / tables / qa + `run.py`；重跑 pages、struct、tables、bm25 四段产出与旧工程逐字节一致
- [x] `scripts/bootstrap.ps1` + `.sh`（light / full / pipeline / dev）+ 启动自检 `preflight`
- [x] 服务端 HTTP 形态：streamable-http + Bearer + `/healthz`；`deploy/` 镜像、compose、Caddy、systemd
- [x] 插件改为远端连接（本机不再需要 Python）
- [ ] 首批提交（DSH 工作区策略禁止写 `.git`，需在完全权限或本机终端执行）
