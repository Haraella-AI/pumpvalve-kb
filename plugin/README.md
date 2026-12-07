# 泵知识库 MCP 连接（DSH 插件）

把服务器上的泵知识库接入 DSH。**本机不需要 Python，也不存语料**——插件只负责带 token 连远端。

## 提供的工具

**检索**

| 工具 | 作用 |
|---|---|
| `mcp__pump__search_book` | 混合检索（向量 + BM25 + RRF），返回子块与父节，可按学科 `scope` 收窄 |
| `mcp__pump__read_page` | 读取指定书页码的整页原文 |
| `mcp__pump__get_figure` | 按图号查询插图（题注、页码、路径） |

**计算**

| 工具 | 作用 |
|---|---|
| `mcp__pump__list_formulas` | 列出可算公式（章节索引 / 按章 / 按关键词），带参数名与单位 |
| `mcp__pump__calculate` | 调用公式，返回数值 + 单位 + 书页码 + 原式 |
| `mcp__pump__list_tables` | 列出 54 张系数表 |
| `mcp__pump__lookup_table` | 按表查值（区间 / 插值 / 精确），带页码与勘误警告 |

计算类工具的设计意图：**不让模型照着检索到的公式文本心算**。书上的印刷值本身可能印错
（p692 的 pv 印成 4.68，实为 4.61），工具返回值才是准的。

## 前置条件

- 服务器已部署 `pump-kb`（见 `deploy/README.md`），且 `https://<域名>/healthz` 返回 ok
- 手上有服务端配置的 `PUMP_KB_TOKEN`

## 配置

```yaml
# plugin/cordis.patch.yml
- insert:
    - id: pump-kb-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: pump
        transport: streamable-http
        url: 'https://pump.example.com/mcp'
        headers:
          Authorization: 'Bearer ${credential:PUMP_KB_TOKEN}'
```

改三处：`url`、`serverName`（多套环境时区分）、凭据里的 token。
`Bearer ` 前缀写在配置里，凭据值只填 token 本身。

`failOnStartupError: false` 是刻意的：远端偶发不可达时，DSH 仍能启动，只是这组工具暂不可用。

## 验证

```bash
# 在服务器或任意能访问它的机器上
python tests/test_http.py     # 需要 PUMP_KB_URL / PUMP_KB_TOKEN
```

在 DSH 里问"离心泵汽蚀余量怎么计算"，应看到一次 `mcp__pump__search_book` 调用，回答带
`[第X章 X.X，第P页]` 引用。

再问"90 m³/h、扬程 50 m 的单级泵，配多大电机"，应看到
`list_formulas` → `calculate(shaft_power)` → `lookup_table(t8_9_k)` → `calculate(motor_power)`
的调用序列，且每一步都带页码。

## 本机开发模式（可选）

改服务端代码时，可临时用 stdio 直连本仓库：

```yaml
transport: stdio
command: '<repo>/.venv/Scripts/python.exe'
args: ['<repo>/server/pump/server.py']
cwd: '<repo>'
```

这条路径要求本机装了 Python 与 `requirements/light.txt`（`scripts/bootstrap.ps1`）。
生产环境不要这么配——多台机器各自装一份环境和语料，正是版本漂移的来源。
