# 泵阀知识库 — DSH MCP 连接

把服务器上的泵阀设计知识库接进 DSH。**本机不需要 Python，也不存语料**：插件只负责带 token 连远端。

- 服务器：`server/pump/server.py`（streamable-http + Bearer）
- 语料：由服务器决定——`/healthz` 的 `books` 字段、`search_book` 的 `books` 字段都能看到
- 计算：`list_formulas` 与 `list_tables` 报多少就有多少
- 工具：7 个，命名空间 `mcp__pump__*`

## 收录哪些书

**由服务器决定，不写在本插件里。** 加一本书要做的是在服务器上建库、重启服务；
插件一行不用改，也不用重装——工具清单、参数 schema、书目列表都由服务端下发。

想知道现在有哪些书，三种办法任选：

| 办法 | 看什么 |
|---|---|
| `curl https://<域名>/healthz` | `books` 数组：slug 与书名 |
| 调一次 `search_book` | 返回里的 `books` 列出本次检索覆盖的 slug |
| 看任意一条检索结果 | `book` 字段就是出处，`read_page` / `get_figure` 可把它传回去 |

多本书时，`read_page` / `get_figure` 不传 `book` 会先查默认书，默认书没有该项则找
**唯一**含它的那本；同一页码/图号在多本书里都有时会返回 `candidates` 要求指定，
不会替你猜。引用格式是 `[书名 第X章 X.X，第P页]`，只有一本书时书名可省。


## 提供的工具

**检索**

| 工具 | 作用 |
|---|---|
| `mcp__pump__search_book` | 混合检索（向量 + BM25 + RRF），返回子块与父节，可按学科 `scope` 收窄 |
| `mcp__pump__read_page` | 读取指定书页码的整页原文 |
| `mcp__pump__get_figure` | 按图号取插图：**图片本身随结果返回**，题注与页码同时给出 |

**计算**

| 工具 | 作用 |
|---|---|
| `mcp__pump__list_formulas` | 列出可算公式（章节索引 / 按章 / 按关键词），带参数名与单位 |
| `mcp__pump__calculate` | 调用公式，返回数值 + 单位 + 书页码 + 原式 |
| `mcp__pump__list_tables` | 列出系数表 |
| `mcp__pump__lookup_table` | 按表查值（区间 / 插值 / 精确），带页码与勘误警告 |

计算类工具的设计意图：**不让模型照着检索到的公式文本心算**。书上的印刷值本身可能印错
（p692 的 pv 印成 4.68，实为 4.61），工具返回值才是准的。

## 前置条件

- 服务器已部署 `pump-kb`（见仓库 `deploy/`），且 `https://<域名>/healthz` 返回 ok
- DSH 凭据里有一条 `PUMP_KB_TOKEN`，值与服务端一致

## 配置

`cordis.patch.yml` 就是全部配置，改三处即可：`url`、`serverName`（多套环境时区分）、凭据里的 token。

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
        closeTimeoutMs: 5000
        maxInstructionBytes: 65536
        failOnStartupError: false
        reconnect:
          enabled: true
          initialDelayMs: 500
          maxDelayMs: 30000
          maxAttempts: 20
```

`url` 带一层 `PUMP_KB_URL` 环境变量兜底：设了就用它，没设就用默认域名。换服务器、或本机
起一个服务联调时，不必改包、不必重装。

`Bearer ` 前缀写在配置里，凭据值只填 token 本身。

## 服务端升级时插件要不要跟着改

**绝大多数情况不用。** 工具清单、参数 schema、协议版本都由服务端下发，插件不硬编码。

| 服务端变化 | 插件 | 说明 |
|---|---|---|
| 新增一本书 | 不改 | 书目与工具清单都由服务端下发；插件文案写的是能力，不是馆藏 |
| 新增 / 删除工具 | 不改 | 服务端的工具列表通知会刷新注册；7 个变 8 个不需要动这里 |
| 工具增删参数 | 不改 | input schema 随工具定义下发 |
| 升级 MCP 协议版本 | 不改 | SDK 优先 `2026-07-28`，自动回退旧修订 |
| 重启、换容器、滚动升级 | 不改 | `reconnect` 指数退避自动回连（0.5 s 起，上限 30 s，20 次） |
| 服务端提示词（INSTRUCTIONS）变长 | 不改（≤64 KB） | `maxInstructionBytes` 已放宽；超了会拒连 |
| 首次检索加载模型慢 | 不改 | `toolCallTimeoutMs` 180 s；模型冷启动实测约 40 s |
| 服务暂时不可达 | 不改 | `failOnStartupError: false`，DSH 照常启动，只是工具暂缺 |
| 换域名 / 换 token | **要改** | 改 `url`（或设 `PUMP_KB_URL`）、改凭据 |
| 服务端低于 1.7.0 | 兼容 | `get_figure` 只回题注与页码，没有内联图片，其余照常 |

**不要改 `serverName`。** 它是钉死的契约：`mcp__pump__*` 一旦改名，会话历史里的工具调用记录
与已配置的权限规则全部作废。多套环境请另装一个包、用不同的 `serverName`。

服务端版本与数据版本会随 `calculate` / `lookup_table` 的 `kb_version` 回传（形如
`1.8.0+d-61e35c751a`）。两台机器报出不同的值，说明数据版本不一致，而不是插件坏了。

## 验证

```bash
# 在服务器或任意能访问它的机器上
PUMP_KB_URL=https://pump.example.com/mcp PUMP_KB_TOKEN=<token> python tests/test_http.py
```

在 DSH 里问"离心泵汽蚀余量怎么计算"，应看到一次 `mcp__pump__search_book` 调用，回答带
`[第X章 X.X，第P页]` 引用。

再问"90 m³/h、扬程 50 m 的单级泵，配多大电机"，应看到
`list_formulas` → `calculate(shaft_power)` → `lookup_table(t8_9_k)` → `calculate(motor_power)`
的调用序列，且每一步都带页码。

问"图6-26 那条曲线说明什么"，`get_figure` 会把图片直接带回对话里，不需要访问服务器文件系统。

## 本机联调（stdio）

改服务端代码时，可以不起 HTTP、桌面端直连本仓库：

```yaml
transport: stdio
command: '<repo>/.venv/Scripts/python.exe'
args: ['<repo>/server/pump/server.py']
cwd: '<repo>'
```

要求本机装了 Python 与 `requirements/full.txt`（`scripts/bootstrap.ps1 -Tier full`）。
**不要**把它当生产形态：每台机器各存一份语料和索引，就会出现"甲和乙都带页码、数字却不同"的版本漂移。

## 排错

| 现象 | 原因 |
|---|---|
| 工具不出现 | 服务器不可达；或凭据缺 `PUMP_KB_TOKEN`（日志会写 `waiting-credentials`） |
| 调用 401 | 凭据里的 token 与服务端不一致 |
| 调用 421 | 服务端设了 `PUMP_KB_ALLOWED_HOSTS` 却没列上你的域名 |
| 首次检索很慢 | 服务端在加载 bge-m3（约 40 s），之后毫秒级 |
| 报 `kb_version` 不一致 | 数据版本不同，不是连接问题 |
