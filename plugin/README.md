# 泵知识库 MCP 连接

把《现代泵理论与设计》知识库以 MCP 工具接入 DSH。检索 + 计算两类能力，共 7 个工具。

## 提供的工具

**检索**

| 工具 | 作用 |
|---|---|
| `mcp__pump__search_book` | 混合检索（向量 + BM25 + RRF），返回子块与父节 |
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

`list_formulas` 不一次返回 90 条：不填参数时给章节索引，填 `chapter` 或 `query` 才展开。

## 前置条件

- 仓库根目录可导入 `server/`、`compute/`（`server/pump/server.py` 会自行把仓库根加入 `sys.path`）
- 数据齐全：`books/modern-pump-design/{pages,sections,chunks,figures}/`、`compute/tables/tables.json`
- 索引已构建：`data/index/` 下有 `bm25.pkl`；有 `embeddings.npy` 则走全装，否则自动退回 BM25
- Python 环境已装 `mcp`、`numpy`、`jieba`；全装另需 `sentence-transformers`

## 配置

`cordis.patch.yml` 以 stdio 方式启动 `server/pump/server.py`。
当前 `command` 指向旧工作区的 `.venv`（依赖齐全），迁移到仓库自带环境后改成
`<repo>/.venv/Scripts/python.exe` 即可。

首次检索调用会加载 bge-m3 模型（实测 38.7 秒）；`toolCallTimeoutMs` 已放宽到 120 秒。
计算类工具不加载模型，毫秒级返回。

## 验证

安装后在 DSH 中提问："离心泵汽蚀余量怎么计算"，应看到一次 `mcp__pump__search_book` 调用，
回答带 `[第X章 X.X，第P页]` 引用。

再问："90 m³/h、扬程 50 m 的单级泵，配多大电机"，应看到
`list_formulas` → `calculate(shaft_power)` → `lookup_table(t8_9_k)` → `calculate(motor_power)`
的调用序列，且每一步都带页码。
