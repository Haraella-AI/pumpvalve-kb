# 泵知识库 MCP 接入说明

| 项目 | 内容 |
|---|---|
| 接入方式 | DSH MCP 客户端（`@deepseek-ai/dsh-mcp-client`）+ 远端 streamable-http |
| 服务端 | `server/pump/server.py`（Python，MCP SDK 2.x 的 `MCPServer`），部署在服务器 |
| 数据 | `books/modern-pump-design/`（语料）+ `compute/`（公式与表）+ `data/index/`（索引），随镜像 |
| 工具命名空间 | `mcp__pump__*` |
| 工具数 | 7（3 检索 + 4 计算），服务版本 1.8.0 |
| 状态 | 7 个工具已通过真实 streamable-http + Bearer 验证 |

---

## 一、架构

```
本机                                   服务器
┌────────────┐   HTTPS + Bearer   ┌──────────────────────────────┐
│ DSH Agent  │ ─────────────────▶ │ Caddy :443 → 127.0.0.1:8848  │
│ mcp__pump__│                    │   server/pump/server.py      │
└────────────┘                    │     ├─ search.py（向量+BM25）│
                                  │     ├─ data/index/           │
                                  │     ├─ books/.../            │
                                  │     ├─ compute/formulas/     │
                                  │     └─ compute/tables/       │
                                  └──────────────────────────────┘
```

服务是常驻进程，TLS 由反代终结，鉴权在服务进程里做（`Authorization: Bearer`）。
本机不装 Python、不存语料；改服务端代码只需重启容器，不必动客户端。
服务端只读，不建库；加一本书在服务器上跑 `pipeline/`，客户端配置不用改。

## 二、七个工具

**检索**

| 工具 | 入参 | 返回 |
|---|---|---|
| `search_book` | `query`（中文，建议带术语）、`top_k`（1–8，默认 5）、`scope`（学科标签，可省略） | 每条含 book / chapter / section / book_page / text / parent_excerpt |
| `read_page` | `book_page`（印刷页码）、`book`（书目 slug，可省略） | 该页完整原文（≤6,000 字）+ 书名 |
| `get_figure` | `fig_id`（如 `图6-26`，兼容 `图6—26`）、`book`（同上）、`inline`（默认 `true`） | **图片本身**（PNG 随结果内联）+ 题注、书页码、尺寸、bbox |

### 多书与 scope

书目由 `books/*/book.yaml` 登记，其中两个字段决定检索范围：

- `domains`：内容属于哪些学科（泵书 = `pump, mechanical`）
- `applies_to`：哪个服务默认能用它（泵书 = `pump`）

`server/pump` 启动后默认加载所有 `applies_to: pump` 的书；`search_book(scope="mechanical")`
在此基础上再按学科收窄。结果里的 `book` 字段标明出处，`read_page` / `get_figure` 可传回它来定位。
没有书匹配时会返回 `没有书匹配 scope=...` 并提示检查 `book.yaml`，不会静默返回空列表。

**书目不在客户端写死。** 加一本书只需在服务器上建库、重启服务：

- 开场白（server instructions）按实际书目生成，列出名与 slug；
- `/healthz` 的 `books` 字段回报 slug / 书名 / domains；
- `search_book` 的 `books` 字段回报本次覆盖的 slug；
- 工具清单与参数 schema 也由服务端下发，插件不用改、不用重装。

**页码/图号在多本书之间怎么定位**：`book` 省略时，先查默认书；默认书没有该项，再找
唯一含它的那本。两本以上都有时会返回 `candidates` 要求指定 `book`，绝不替你选。
显式传了 `book` 就只查那一本——找不到就是找不到，不会偷偷换成别的书。

**计算**

| 工具 | 入参 | 返回 |
|---|---|---|
| `list_formulas` | `query`（关键词，空格分词取"与"）、`chapter`；都不填给章节索引 | id / 名称 / 书页 / **参数名及单位** / 返回单位 |
| `calculate` | `formula_id`、`params`（字典，键名与参数名一致） | value / unit / book_page / latex / validity / **lookups** / cite / **kb_version** |
| `list_tables` | `query`、`chapter`；都不填返回 54 张表摘要 | table_id / 表号 / 名称 / 书页 / 键 / 列 |
| `lookup_table` | `table_id`、`key`、`column`（多列表必填） | value / unit / book_page / note / **warning** / cite / **kb_version** |

### 为什么要有计算工具

模型照着检索到的公式文本心算，会照抄书上的印刷错误。**书是真的会印错**：

- p692 `pv = 0.48 × 9.6 = 4.68`，实为 **4.61**
- p149 `v₁ = 0.593/(π×0.7²) = 1.54`，代入式丢了 `/4`，字面算得 0.385
- p574 平衡孔面积印成 `(3.02×10⁻¹)²`，实为 `(3.02×10⁻⁴)²`

`calculate` / `lookup_table` 返回的是经 159 条公式断言、256 条表断言校过的值，
并带 `warning` 说明"书上印 X，本库按 Y"。服务端提示词要求模型原样转述。

### list_formulas 为什么分层

94 个公式一次全吐会让模型挑错。不填参数时只给章节索引（15 章各几条 + 代表 id），
填 `chapter` 或 `query` 才展开成清单。

### 多词查询

`query` 按空格、顿号、逗号分词，多词之间取**"与"**。分词后会先滤掉"计算""公式""值"
这类泛词——否则用户写"扬程 计算"时，"计算"会抢走选择权，返回一堆不相干的。

若没有同时命中的公式，退到最有区分度的那一个词（先看谁在名称里命中得多，再看命中总数少的），
并在返回的 `hint` 里说明"已按 X 匹配"，不假装是完整匹配。

### calculate 的 lookups

有些公式内部会查表取系数：`motor_power` 要查表8-9 的 k 和表8-10 的 ηt，但这些系数
不出现在入参里。1.2.0 起 `calculate` 把这些内部查表结果一并返回：

```json
"lookups": [
  {"table_id": "t8_9_k",  "label": "表8-9",  "key": 16.24, "value": 1.15, "book_page": 247},
  {"table_id": "t8_10_eta_t", "label": "表8-10", "key": "直联传动", "value": 1.0, "book_page": 247}
]
```

不加这个字段时，模型只能凭记忆写"ηt=1.0"，等于把一个可核实的数降级成猜测。

## 三、服务端使用规则（随连接注入系统提示）

```
1. 用户提出泵相关问题时，必须先调用 search_book 检索，不得凭记忆作答。
2. 检索结果不足或片段不完整时，可换关键词重试，或用 read_page 读取该页完整原文。
3. 回答必须标注出处：[第X章 X.X，第P页]；涉及插图时注明"图X-Y"。
4. 数值、公式、系数只能来自检索结果或 read_page 原文，禁止自行推算或补全。
5. 检索结果与问题无关时，明确回答"本书未涉及该内容"。
6. 多轮追问时，每次都要用本轮问题重新检索。
```

这一段是保证"不瞎编"的关键——它由服务器提供，用户无需写提示词。
完整版更长（含工具调用顺序、判据类问题的走法），见 `server/pump/server.py` 的 `INSTRUCTIONS`。

## 四、配置

`plugin/cordis.patch.yml`（生产形态，本机不装 Python）：

```yaml
- insert:
    - id: pump-kb-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: pump
        transport: streamable-http
        url: !!js "process.env.PUMP_KB_URL || 'https://pump.example.com/mcp'"
        headers:
          Authorization: 'Bearer ${credential:PUMP_KB_TOKEN}'
        expandTemplates: true
        toolCallTimeoutMs: 180000
        startupTimeoutMs: 60000
        maxInstructionBytes: 65536
        failOnStartupError: false
        reconnect:
          enabled: true
          initialDelayMs: 500
          maxDelayMs: 30000
          maxAttempts: 20
```

三处可改：`url`（或设 `PUMP_KB_URL` 环境变量覆盖）、`serverName`（多套环境时区分）、DSH 凭据里的 `PUMP_KB_TOKEN`。
`Bearer ` 前缀写在配置里，凭据值只填 token 本身。

`toolCallTimeoutMs` 设 180 秒，是因为**首次检索要加载 bge-m3 模型**（实测冷启动 38.7 秒），后续调用在 1 秒内。
计算类工具不加载模型，毫秒级返回。

`failOnStartupError: false` 是刻意的：远端偶发不可达时 DSH 仍能启动，只是这组工具暂不可用。
`reconnect` 负责服务重启、重建镜像后自动回连，不必重启 DSH。
本机直连做开发时的 stdio 配置见第六节。

## 五、安装与验证

**服务器侧**

1. `cd deploy && cp .env.example .env`，把 `PUMP_KB_TOKEN` 换成随机值；
2. `docker compose up -d --build`（或 systemd：见 `deploy/README.md`）；
3. `curl https://<域名>/healthz` → `{"status":"ok","version":"1.8.0","kb_version":"1.8.0+d-…","books":[{"slug":"modern-pump-design","title":"现代泵理论与设计"}]}`。
   书目就在 `books` 里——加书之后这里会自己变，不必改客户端。

**客户端侧（每台本机）**

4. 安装 bundle，填 `url` 与凭据（配置见第四节）；
5. 自测：

   ```powershell
   $env:PUMP_KB_URL='https://pump.example.com/mcp'
   $env:PUMP_KB_TOKEN='<token>'
   python tests/test_http.py
   ```

服务端自己的自检（不加载模型，秒级）：

   ```powershell
   python tests/test_compute.py        # 54 表 256 条 + 94 公式 159 条 + 轻装检索
   python tests/test_catalog.py        # book.yaml 契约与 scope 筛选
   python tests/test_multibook.py      # 两本假书：跨书 RRF 与分书索引
   python tests/test_preflight.py      # 启动自检本身
   python tests/test_tools.py          # 7 个工具、契约与回归（会加载模型）
   ```

6. 实测检索：问"离心泵汽蚀余量怎么计算"，返回 3 条证据，落在第 5 章：
   - `5.5 装置汽蚀余量的计算方法` p93
   - `5.5 装置汽蚀余量的计算方法`（续表）p93
   - `5.6 汽蚀试验和临界汽蚀余量` p95
7. 实测计算（真实 streamable-http，server 1.8.0）：
   - `list_formulas()` → 章节索引，15 章 94 个公式
   - `list_formulas("轴径")` → `shaft_min_diameter` 等（中文逐字兜底生效）
   - `list_formulas("扬程 计算")` → 6 条，泛词"计算"被滤掉，没有抢走选择权
   - `calculate("pipeline_velocity", {q_m3s: 0.025, d_m: 0.1})` → 3.183 m/s，第6章 149 页
   - `calculate("motor_power", {P_kW: 16.24, drive: "直联传动"})` → 18.676 kW，
     `lookups` 带回 表8-9 → 1.15、表8-10 → 1.0，各带页码
   - `lookup_table("t8_9_k", 90, "电动机")` → 1.10，表8-9 第247页
   - `lookup_table("t8_14_kl2_multistage", 190)` → 1.038 + 勘误 warning
   - 缺参、超范围查表均被拒并给出可用参数/范围

## 六、本地开发（stdio）

生产是 HTTP，但改服务端代码时不必每次重建镜像：本机跑 `python -m server.pump.server`
以 stdio 直连，DSH 插件临时改成：

```yaml
transport: stdio
command: '<repo>/.venv/Scripts/python.exe'
args: ['<repo>/server/pump/server.py']
cwd: '<repo>'
```

这条路径要求本机有 Python 与 `requirements/light.txt`。**不要**把它当生产形态：
每台机器各存一份语料和索引，就会出现"甲和乙都带页码，数字却不同"的版本漂移。

HTTP 模式的服务端参数：

```bash
python -m server.pump.server --http --host 0.0.0.0 --port 8848 --token <token>
```

- `--host 0.0.0.0` 且没设 token 时，启动会打印警告（任何人都能调用）；
- `/healthz` 不需要鉴权，供容器与反代探活；
- `PUMP_KB_TOKEN` 环境变量等价于 `--token`；
- 服务是无状态 + JSON 响应，可多副本，不依赖 SSE 长连接；
- **Host 头默认不校验**。mcp SDK 只要看到 `--host` 是 `127.0.0.1` 就自动只放行 localhost，
  而反代会把原始域名转发进来（`deploy/Caddyfile` 的 `header_up Host {host}`），
  这一层开着会让所有外部请求 421。要开 DNS rebinding 防护就显式写
  `PUMP_KB_ALLOWED_HOSTS=pump.example.com`（逗号分隔，支持 `域名:端口`）。

## 七、运维注意

| 事项 | 说明 |
|---|---|
| 首次检索慢 | 模型加载实测 38.7 秒；服务常驻，只有容器启动后第一次检索慢 |
| 内存占用 | 全装常驻约 2.1 GB；轻装（BM25）约 147 MB |
| 索引更新 | 重跑 `pipeline/index` 后 `docker compose up -d --build` |
| 日志 | `docker logs -f pump-kb`；systemd 用 `journalctl -u pump-kb -f` |
| 版本漂移 | `kb_version` 随 `calculate` / `lookup_table` 回传；两台机器报出不同值，说明数据版本不一致 |
| 权限 | 七个工具均为只读，建议在 DSH 权限设置中设为免审批 |

## 八、产物

| 文件 | 说明 |
|---|---|
| `server/pump/server.py` | MCP 服务（7 工具 + 使用规则 + HTTP/Bearer） |
| `server/common/catalog.py` | 书目登记：读 book.yaml，按 domains / applies_to 挑书 |
| `server/common/search.py` | 检索内核（全装 / 轻装两档，可跨书 RRF） |
| `server/common/preflight.py` | 启动自检：缺依赖/语料就报人话 |
| `server/common/paths.py` | 路径唯一出口 |
| `compute/formulas/` | 94 个公式（`parts/` 按章分片） |
| `compute/tables/` | 54 张系数表 + 查询引擎 |
| `deploy/` | 服务器部署：镜像、compose、Caddy、systemd |
| `plugin/` | DSH 接入 bundle（远端 streamable-http） |
| `tests/` | 快速自检、进程内工具测试、stdio 与 HTTP 传输测试 |
