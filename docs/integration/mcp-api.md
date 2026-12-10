# MCP 接口

服务端实现位于 `server/pump/server.py`，基于 Python 与 MCP SDK 2.x，以远端 streamable-http 传输，使用 Bearer 鉴权。工具命名空间为 `mcp__pump__*`，共 7 个工具，服务版本 2.1.0。

```
本机 DSH ──HTTPS + Bearer──▶ Caddy :443 ──▶ 127.0.0.1:8848 ──▶ books/ compute/ data/index/
```

TLS 由反向代理终结，鉴权在服务进程内完成。服务为只读，不执行建库操作；修改服务端代码后重启进程即可生效。

## 1. 检索工具

| 工具 | 入参 | 返回值 |
|---|---|---|
| `search_book` | `query`（中文，建议包含专业术语）、`top_k`（1–8，默认 5）、`scope`（学科标签，可省略） | 每条结果含 book、book_title、chapter、section、book_page、text（原子单元边界截断，带 truncated）、parent_excerpt；顶层含 mode（hybrid/bm25）与降级原因 model_note；某本书的索引坏了会列在 unavailable 里，其余书照常返回 |
| `read_page` | `book_page`（印刷页码，必须整数）、`book`（书目 slug，可省略） | 该页完整原文（不超过 6,000 字，按原子单元截断）与书名；几本书都有该页时返回 candidates |
| `get_figure` | `fig_id`（如 `图6-26`，兼容 `图6—26`/`图 6 - 26`）、`book`、`inline`（默认 `true`） | 图片文件（PNG 内联返回）与题注、书页码、尺寸、bbox；跨书或重复图号返回 candidates，不做子串猜测 |

**书目与 scope。** 书目由 `books/*/book.yaml` 登记，其中 `domains` 字段声明内容所属学科，`applies_to` 字段声明适用的服务。`scope="mechanical"` 在默认书目集合上进一步按学科收窄。无书目匹配时返回 `没有书匹配 scope=...`，不会静默返回空结果。

**书目不在客户端固定。** 新增书籍只需在服务器建库并重启服务，开场白与 `search_book` 的 `books` 字段会相应更新。

**跨书定位。** 页码、图号、表号只在书内唯一，不是全局键。省略 `book` 时服务端在全部书目里找：只有一本书有该项就直接返回，两本以上都有则返回 `candidates` 与 `reason`，要求调用方按 `book` 重调，**默认书目不优先**。计算类工具的书名取自资产自身所属的书，与库里有几本书无关。

## 2. 计算工具

| 工具 | 入参 | 返回值 |
|---|---|---|
| `list_formulas` | `query`（关键词，按空格分词后取交集）、`chapter`、`book`（可省略）；均不填写时返回按书分组的章节索引 | id、book、book_title、名称、书页、参数名及单位、返回单位 |
| `calculate` | `formula_id`、`params`（键名与参数名一致）、`book`（跨书重名时必填） | value、unit、book、book_title、book_page、latex、validity、lookups、cite（含书名）、kb_version |
| `list_tables` | `query`、`chapter`、`book`（可省略）；均不填写时返回全部表的摘要 | book、book_title、table_id、表号、名称、书页、键、列 |
| `lookup_table` | `table_id`、`key`、`column`（多列表必填）、`book`（跨书重名时必填） | value、unit、book、book_title、table_title（表名，不是书名）、book_page、note、warning、cite（含书名）、kb_version |

**设置计算工具的原因。** 原书存在印刷错误，模型对检索所得的公式文本心算时会照抄错误结果，例如 p692 将 `0.48 × 9.6` 印为 `4.68`，正确值为 `4.61`。`calculate` 与 `lookup_table` 返回经 159 条公式断言、262 项表格自检（196 条单表断言、12 条跨表组合断言、54 张表的结构不变量）校验后的数值，并以 `warning` 字段说明原书印刷值与库内取值。完整勘误清单见 [公式](../data/formulas.md)。

**`list_formulas` 的分层返回。** 94 条公式一次性返回会增加模型选择错误的概率。不填写参数时只返回章节索引，指定 `chapter` 或 `query` 时才展开为清单。

**多词查询。** `query` 按空格、顿号、逗号分词后取交集，并先滤除「计算」「公式」「值」等泛词，避免「扬程 计算」中的「计算」占据选择权重。若无同时命中的公式，则退化为命中区分度最高的单个词，并在返回的 `hint` 字段中说明实际匹配方式。

**`lookups` 字段。** 部分公式内部会查表获取系数，例如 `motor_power` 查询表8-9 的 k 与表8-10 的 ηt。这些系数不出现在入参中，但结果依赖它们，因此一并返回：

```json
"lookups": [
  {"table_id": "t8_9_k",      "label": "表8-9",  "key": 16.24, "value": 1.15, "book_page": 247},
  {"table_id": "t8_10_eta_t", "label": "表8-10", "key": "直联传动", "value": 1.0, "book_page": 247}
]
```

缺少该字段时，模型只能凭记忆填写系数值，等于将可核实的数值降级为推测。

## 3. 服务端回答规则

规则开头的「适用性」一节先判断是否需要调用，其余分检索、计算、出处标注、表达、典型路径五部分：前两部分约束工具调用，后两部分约束输出。完整文本见 `server/pump/server.py` 的 `_RULES` 常量，此处只列要点。

**提示词是常驻上下文。** DSH 将 `instructions` 拼成 `### MCP server: pump` 一节，作为 systemPrompt 的 `mcp:pump` section 注入每一轮（`@deepseek-ai/dsh-mcp-client` 的 `server-context.ts`），与相关性无关，连接成功即存在。DSH 默认上限为 32,768 字节（`maxInstructionBytes`），**超出会使整个连接启动失败，而非截断**，7 个工具一同消失。故体积须作为约束管理：当前约 6.0 KB，`tests/test_prompt.py` 卡在 16 KiB，并校验提示词点名的工具与公式 id 真实存在。

「该不该调用」分两处表述：`search_book` 的 description 陈述适用范围与反向边界（模型选择工具时所读的正是工具描述），instructions 的「适用性」仅作首屏判断。DSH 侧不按相关性过滤，故不存在「不该调用时自动隐藏工具」的机制。

### 3.1 适用性与检索、计算

| 部分 | 约束 |
|---|---|
| 适用性 | 仅泵阀的原理、选型、计算、结构、材料、密封、故障、试验适用；闲聊、致谢、复述上文数值及无关问题均不调用工具 |
| 一、检索 | 先 `search_book` 再作答；片段被截断时用 `read_page`；跨书歧义须用 `book` 指定，不得猜测；无关问题直接答复未涉及；追问涉及不同对象时重新检索 |
| 二、计算 | 数值须经 `calculate` 或 `lookup_table` 求得，不得心算或推算；离散选型先用 `list_tables` 查表；`lookups` 与 `warning` 原样使用；判据类问题以 `calculate` 调用 `formula_id="seal_pv_check"` / `"shaft_safety_check"`，依其 `conclusion` 作答 |

### 3.2 输出格式

出处并入正文：不设短码，也不在文末另立清单。每处依赖原文的论断，在句中括注书名与页码，有章节、表号或图号者一并写明；公式与插图同样随文括注。

| 项目 | 规定 |
|---|---|
| 括注 | 紧随论断、置于句号之前，如「（《现代泵理论与设计》第249页）」「（《现代泵理论与设计》5.5 节，第91页）」。同一论断只需一处 |
| 括注内容 | 检索类结果用 `book`/`book_title`/`chapter`/`section`/`book_page`；计算类用 `book`/`book_title`/`cite`（`lookup_table` 的 `table_title` 是表名，书名取 `book_title`）。书名为必写项，不得出现「第X章」一类占位符 |
| 公式 | 行内用 `$...$` 并在同一行闭合；独立公式的起始与收尾 `$$` 必须各自独占一行，写出后括注来源。收尾 `$$` 写在行末会被渲染器当作未闭合围栏，把其后内容全部吞成代码块 |
| 式号 | 原文有式号时可写出；式号只能取自原文，该式内容须已写出，编号不确定时只写式子 |
| 插图 | 内联在引用它的段落处，句中或图下括注「（《现代泵理论与设计》图6-26，第129页）」 |
| 摘录块 | Markdown 引用块独占段落，块内只放原文，末行以 `—— 《书名》章节，页码` 署名；超过三行或 200 字用「……」截断，解读另起一段 |
| 回答结构 | 不套固定模板：按问题性质选择，单点事实一两句直答，内容多时才加二级标题 |
| 表格 | 表头、分隔行、数据行各自成行，表格前后留空行，不与段落同行；单位写入表头或单元格 |
| 数值 | 保留与原书一致的有效数字，单位使用工具返回值，不自行换算 |

正文括注：

```text
按扭矩确定泵轴最小直径（《现代泵理论与设计》第249页）。
装置汽蚀余量按有效汽蚀余量与必需汽蚀余量之差计算（《现代泵理论与设计》5.5 节，第91页）。
```

独立公式的正确与错误写法（写出后括注来源）：

```text
正确：
$$
P=\frac{\rho gQH}{1000\eta}=35.93\ \mathrm{kW}
$$
（《现代泵理论与设计》第247页）

错误（收尾 $$ 在行末，其后全部内容会被吞进公式块）：
$$P=\frac{\rho gQH}{1000\eta}=35.93\ \mathrm{kW}$$
```

摘录块：

```text
> 泵轴的直径应按其承受的外载荷（拉、压、弯、扭）和刚度及临界转速条件确定。
>
> —— 《现代泵理论与设计》第8章 8.2.2，第249页
```

`book`、`book_title`、`chapter`、`section`、`book_page` 为检索类括注素材；`calculate` 与 `lookup_table` 返回 `book`、`book_title` 与 `cite`（书名、章节或表号与页码的完整文本），可直接取用。`lookup_table` 的 `table_title` 字段是表名，书名统一在 `book_title`。返回中不再有 `short`：原「行内短码 + 文末出处清单」的做法已取消，出处一律随文括注。

**跨书重名。** 表号、公式 id 与页码都只在书内唯一。跨书重名时，工具返回 `reason`（`ambiguous_page` / `ambiguous_figure` / `ambiguous_table` / `ambiguous_formula`）与 `candidates`，按其中的 `book` 重调即可。

**未知书目。** `calculate`、`lookup_table`、`list_formulas`、`list_tables`、`read_page`、`get_figure` 收到未登记或本服务不适用的 `book` 时，返回 `reason="unknown_book"` 与可用书目列表（`books`），而不是空结果或内部异常。`search_book` 遇到某本书索引不可用时只跳过该书，并在 `unavailable` 里报出原因，其余书的结果照常返回。

**书目归属。** 计算类工具只在本服务适用的书目（`book.yaml` 的 `applies_to`）里解析：将来新增一本只给阀服务用的书，泵服务不会用它的公式或系数表答题。

## 4. 客户端配置

**图形界面。** 安装插件后打开「泵阀知识库」，点击 `pump-kb-mcp` 一行的配置入口，服务地址、连接超时与工具调用超时均为表单字段（凭据名固定为 `PUMP_KB_TOKEN`，不在表单里改），保存后立即重连。

**配置默认值。** 位于 `plugin/cordis.patch.yml`，用于批量部署：

```yaml
- insert:
    - id: pump-kb-mcp
      name: '@local/pump-kb-mcp-connection'
      config:
        url: ''
        tokenRef: PUMP_KB_TOKEN
        startupTimeoutMs: 60000
        toolCallTimeoutMs: 180000
```

表单保存的值写入 profile 的 `cordis.patch.yml`（用户层），覆盖此处的默认值；「恢复默认」删除的即为该覆盖层。`serverName`（代码中的 `pump`）不是配置项，而是 `mcp__pump__*` 的命名约定，修改后会话历史与权限规则将失效。

令牌以 `${credential:PUMP_KB_TOKEN}` 模板形式存在，明文只保存在 DSH 凭据库中。

`toolCallTimeoutMs` 默认为 180 秒，原因是全量档首次检索需加载 bge-m3 模型（冷启动 38.7 秒），后续调用在 1 秒内完成；轻量档 BM25 首次检索为 0.3 秒。计算类工具不加载模型，响应在毫秒级。

连接由 DSH 的 MCP 连接管理器托管。服务不可达时仅对应工具暂缺，DSH 可正常启动；服务重启后自动重连，无需重启 DSH。

## 5. HTTP 接口

```bash
export PUMP_KB_TOKEN='<token>'
python -m server.pump.server --http --host 0.0.0.0 --port 8848
```

- `/healthz` 不需要鉴权，只返回 `{"status":"ok"}`，供容器与反向代理探活；其余路径要求 `Authorization: Bearer <token>`。
- token **只从环境变量 `PUMP_KB_TOKEN` 读取**，不再接受 `--token` 参数（进程参数对同机用户可见）。`--host` 不是环回地址时，token 为空/过短/是占位值，进程直接退出 2。
- 服务无状态，返回 JSON，可部署多副本，不依赖 SSE 长连接。
- **Host 头默认不校验。** MCP SDK 在 `--host` 为 `127.0.0.1` 时自动仅放行 localhost，而反向代理会转发原始域名，该检查开启时所有外部请求将返回 421。需要开启 DNS rebinding 防护时，显式设置 `PUMP_KB_ALLOWED_HOSTS=pump.example.com`（逗号分隔，支持 `域名:端口`）。

## 6. 本地开发

修改服务端代码时可绕过反向代理，使用 stdio 直连。该方式要求本机具备 Python 环境与 `requirements/light.txt` 中的依赖：

```yaml
transport: stdio
command: '<repo>/.venv/Scripts/python.exe'
args: ['<repo>/server/pump/server.py']
cwd: '<repo>'
```

该方式不应作为生产形态使用。每台机器各自保存语料与索引会导致版本漂移，即不同机器对同一问题给出带页码但数值不同的答案。
