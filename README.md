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

当前实例：`https://<服务器 IP>/mcp`（2 核 1.7 GB，轻装 BM25；纯 IP 用 Caddy 内部 CA 签证书，
客户端需 `NODE_EXTRA_CA_CERTS`）。实际地址不在仓库里，装好插件后在插件页的图形配置里填。
细节见 [deploy/README.md](deploy/README.md)。

好处不只是省机器：语料与索引只有一份，不会出现“甲和乙都带页码、数字却不同”的版本漂移。

## 快速开始

**服务器**（Docker 最省事）：

```bash
cd deploy && cp .env.example .env     # 填 PUMP_KB_TOKEN
docker compose up -d --build
curl -s http://127.0.0.1:8848/healthz
```

不用 Docker 就看 [deploy/README.md](deploy/README.md) 的 systemd 路径。两者都默认装**全装**（向量 + BM25），模型不打进镜像，首次检索前建议预热。

已经按"无 Docker + 只有 IP + 轻装"实际部署过一次，逐条命令与踩过的坑记在
[服务器部署手册](docs/服务器部署.md)，照着走能直接复现（含 `default_sni` 这类只有 IP 部署才会遇到的坑）。

**本机**：装 `plugin/` 的 bundle，不需要 Python。安装与配置步骤见
[插件安装手册](docs/插件安装.md)；想让 Agent 自己装，把
[插件安装提示词](docs/插件安装提示词.md) 整块发给它即可。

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
`books/` 是仓库内容；`data/index/` 不是——它是构建产物（`.gitignore` 里），clone 下来没有，
`bootstrap.sh` 会顺手建一次 BM25 索引。装哪一档都能读同一份 `books/`。

全装首次检索会加载 bge-m3（约 2.2 GB）。模型查找顺序：`PUMP_KB_MODEL` 环境变量 →
`data/models/<name>/` 本地缓存 → HuggingFace 下载到 `HF_HOME`。
把模型放在 `data/models/bge-m3/` 就能离线跑；`index_meta.json` 只记模型 ID，不记路径，
所以同一份索引换机器、进容器都不用改。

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
├── plugin/                       # DSH 插件 bundle：清单 + 补丁 + 中英文案 + 图标
├── deploy/                       # 服务器部署：镜像、compose、反代、鉴权
├── data/                         # 构建产物与发布包（不进 git）
│   ├── index/                    # embeddings.npy、bm25.pkl
│   ├── release/                  # 版本化数据包 + manifest
│   └── work/                     # 中间产物、调试输出
├── docs/                         # 设计、规范、报告、ADR
├── scripts/                      # bootstrap（装环境）+ check_env（自检）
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

DSH 插件 bundle：`package.json`（清单与导出）、`cordis.patch.yml`（连接配置）、`locale/`（中英文标题与描述）、`icon.svg`、`README.md`（插件详情页）。它把 MCP 服务接进 DSH——远端 streamable-http + Bearer，本机不装 Python、不存语料。不单独开仓库——版本要和服务端联动。

服务端升级时插件通常不用改：工具清单与参数 schema 由服务端下发，`reconnect` 负责服务重启后回连，`failOnStartupError: false` 让服务不可达时 DSH 仍能启动。唯一钉死的是 `serverName: pump`——改了 `mcp__pump__*` 就变，会话历史与权限规则全部作废。

### `deploy/`

服务器部署物：`Dockerfile`、`docker-compose.yml`、反向代理与鉴权配置、`systemd` 单元、`.env.example`。这里只放“怎么跑起来”，不放业务代码。

### `data/` —— 产物层（不进 git）

| 子目录 | 放什么 | 为什么不在版本库 |
|---|---|---|
| `index/` | `embeddings.npy`、`bm25.pkl` | 二进制不可 diff，脚本几分钟可重建 |
| `release/` | 预留：版本化数据包 + `manifest.json`（生成脚本未实现） | 发布物，按版本分发 |
| `work/` | 解析中间件、调试输出、临时截图 | 一次性 |

**进 git 的只有**：文本语料、插图、核过的公式与表。**不进**：索引、模型权重、PDF 原件。

### `docs/`

给人读的：架构决策（ADR）、原子块规范、核表作业规范、公式脚本化规范、检索评测报告、MCP 接入说明，以及两本操作手册——[服务器部署](docs/服务器部署.md)（无 Docker、只有 IP、轻装档的完整路径）与[插件安装](docs/插件安装.md)（含[可直接发给 Agent 的安装提示词](docs/插件安装提示词.md)）。

### `scripts/`

入口脚本，不放业务逻辑：`bootstrap.ps1` / `bootstrap.sh`（按 `light` / `full` / `pipeline` / `dev` 装依赖）与 `check_env.py`（环境自检，可随时单独跑）。建库与发版走 `python -m pipeline.run`，不再另设壳脚本。

### `tests/`

代码级验证，与 `pipeline/qa/` 的区别是：`qa/` 审**数据**（跑一次全量），`tests/` 审**代码**（每次提交都跑）。含公式断言、表断言、工具 schema 契约、检索回归集。

## 命名与版本约定

- **目录名用 ASCII**：`books/modern-pump-design/`，中文书名写在 `book.yaml` 的 `title` 字段。理由是服务器、打包、日志三处都不必处理中文路径编码。
- **服务名与仓库名解耦**：仓库叫 `pumpvalve-kb`，服务叫 `pump` / `valve`。`mcp__pump__*` 已写进 DSH 配置，不随仓库改名。
- **学科标签**：`book.yaml` 的 `domains`（内容属哪门学科）与 `applies_to`（哪个服务默认能用）决定检索范围，`search_book(scope=...)` 可按学科收窄。加书时这两个字段必填，缺了直接启动报错——不允许靠目录名猜。
- **馆藏由服务端自报**：书目写在 `books/*/book.yaml`，不写进插件文案、也不写进工具描述。开场白、`/healthz` 的 `books`、`search_book` 的结果各自回报当前书目，加书只需重启服务，客户端不用改。
- **数据版本**：`kb_version` = 服务版本 + 数据内容哈希（如 `1.8.0+d-61e35c751a`），随 `calculate` / `lookup_table` 回传。用内容哈希而非时间戳，同样的数据在任何机器上算出同一个值，才能拿来比对。没有它，本机部署会出现“同事 A 和新同事 B 答案不同却都带页码”。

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
- [x] 插件 bundle 重做：中英文标题/描述（`locale/`）、原创图标、README 详情页、连接配置；并修好 Profile 里指向已删旧工作区的悬空安装
- [x] 插件兼容服务端升级：工具清单随服务端下发，`reconnect` 自动回连，`failOnStartupError: false` 保证服务不可达时 DSH 照常启动，`url` 可由 `PUMP_KB_URL` 覆盖
- [x] 多书就绪：开场白与 `/healthz` 自报书目，`read_page` / `get_figure` 跨书唯一定位、歧义时返回 `candidates` 要求指定；插件文案不再列举具体书
- [x] 全量体检：修掉绑 `127.0.0.1` 时反代请求被 421 拒的 Host 校验问题、`lookup_table` 传非数值键抛异常、`book` 参数未校验可穿出 `books/`、systemd 只写目录缺失导致启动失败
- [x] `get_figure` 改为**内联图片**（PNG 随结果返回，中位 12 KB、最大 210 KB），本机不必访问服务器文件系统；`inline=false` 可只要元数据
- [x] 真实部署一次：阿里云 2 核 1.7 GB / Ubuntu 26.04 / 无 Docker，轻装 BM25 + systemd + Caddy（IP 证书，`default_sni`），公网 443 端到端通了 7 个工具
- [x] 修掉轻装档 `search_book` 直接报错的问题（`_load_model()` 不再把 ImportError 抛给 MCP 框架，降级 BM25 并留日志），补 `tests/test_search_light.py`
- [x] 插件配置图形化：`index.js` 把服务器登记给 `ctx.mcpManager`，`client.js` 往 `plugins.row.config` 注册表单；令牌走 `ctx.remote.credentials`，配置里只有凭据名
- [x] 两本操作手册 + 一份 Agent 提示词：[服务器部署](docs/服务器部署.md)、[插件安装](docs/插件安装.md)、[插件安装提示词](docs/插件安装提示词.md)
- [ ] 本机改动尚未提交（DSH 工作区策略禁止写 `.git`，需在完全权限或本机终端执行）
