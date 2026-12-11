# MCP 接口

服务端实现位于 `server/pump/server.py`，基于 Python 与 MCP SDK 2.x，以远端 streamable-http 传输，使用 Bearer 鉴权。工具命名空间为 `mcp__pump__*`，共 8 个工具，服务版本 2.2.0。

```
本机 DSH ──HTTPS + Bearer──▶ Caddy :443 ──▶ 127.0.0.1:8848 ──▶ books/ compute/ data/index/
```

TLS 由反向代理终结，鉴权在服务进程内完成。服务为只读，不执行建库操作；修改服务端代码后重启进程即可生效。

## 1. 检索工具

| 工具 | 入参 | 返回值 |
|---|---|---|
| `search_book` | `query`（中文，建议包含专业术语）、`top_k`（1–8，默认 5）、`scope`（学科标签，可省略） | 每条结果含 book、book_title、chapter、section、section_id、book_page、text（片段，原子单元边界截断，≤900 字，带 truncated）、scripted；顶层含 mode（hybrid/bm25）与降级原因 model_note；某本书的索引坏了会列在 unavailable 里，其余书照常返回 |
| `read_page` | `book`（必填，书目 slug 或书名）、`book_page`（印刷页码，整数；前置页可为 0 或负数）、`offset`（默认 0）、`limit`（默认 6,000，上限 20,000） | 该页原文（按原子单元截断）、truncated、total_chars、offset、next_offset、scripted 与书名；被截断时用 `next_offset` 续读 |
| `read_section` | `section_id`（全局节 id，取自检索结果，如 `modern-pump-design:8.1.6`）、`offset`、`limit`（默认 6,000，上限 20,000） | 整节全文（由 chunk 拼全，不受 `sections.jsonl` 的 3,000 字截断）、每个页边界的 `[第N页]` 标记、truncated、total_chars、next_offset、pages、按页的 scripted，以及 `missing_chunks`（仅当 `chunk_ids` 与 `chunks.jsonl` 不同步时出现）；被截断时用 `next_offset` 续读 |
| `get_figure` | `book`（必填，slug 或书名）、`fig_id`（如 `图6-26`，兼容 `图6—26`/`图 6 - 26`）、`inline`（默认 `true`） | 图片文件（PNG 内联返回）与题注、书页码、尺寸、bbox；同一本书内重复图号返回 candidates，不做子串猜测 |

**`book` 是引用，不是过滤。** 页码与图号只在书内唯一，正文里的「图19—2」不携带书名，所以 `read_page` / `get_figure` 的 `book` 必须显式给出，取自检索结果的 `book` 字段（也接受书名）。服务端不再跨书兜底、也不再猜默认书：`book` 为空或未登记时返回 `reason="unknown_book"` 与可用书目（`slug` + 书名）。公式 id 与表号则把归属写进 id 本身（见第 2 节），所以计算类工具不需要 `book`；`read_section` 同理，节 id 自带书目前缀。

**按页还是按节。** 页是物理单位，节是语义单位：276/509 个节跨页（中位跨 2 页），读一页经常被切断；而节全文中位 1,069 字（含 `[第N页]` 标记），与页（中位 1,181 字）相当。所以片段不够时先用 `read_section`；用户明确给页码、或只需要某一页时才用 `read_page`。`read_section` 从 `chunk_ids` 拼全文，不读 `sections.jsonl` 里那份截到 3,000 字的 `text`。页标记按 chunk 的起始页，跨页 chunk 的尾部仍近似；要精确页文本时用 `read_page`。

**`scripted` 跟着页面走。** `search_book` 的每条命中、`read_page` 与 `read_section` 的返回都带 `scripted`：已脚本化的公式与表，条目带全局 id、参数签名（公式）或键列（表）。公式条目另带 `note`：书上算例的代人数值、易错点，以及与相邻公式的先后关系（如 `H_p` 既是盖板力也是平衡孔泄漏量的输入）。没有 `note` 时，`name="平衡孔平衡力 A"` 只能靠猜；有了它，模型可以照同页例题组参数、并避开印错的式子。空数组表示查过、没有——模型据此决定能否 `calculate` / `lookup_table`，不必再先查一遍目录。这些信息由页面资产索引给出，覆盖率约 9.3%（80/859 页），不会给每次检索都塞满内容；`note` 中位 112 字、最长 400 字，一次检索（5 条命中）约多 470 字。

**为什么不再返回父节全文。** `parent_excerpt` 曾把命中所属小节的前 3,000 字一并返回，占检索结果体积的 70–80%；但它是节级文本、页码是页级，61% 的命中与节起始页不同，引用时容易错页；而且截取从节首开始，长节里命中可能根本不在摘录内。现在只回片段，需要上下文时用 `read_section` 读整节（中位 1,069 字，由 chunk 拼全），只有按页读取才用 `read_page`。

**书目与 scope。** 书目由 `books/*/book.yaml` 登记，其中 `domains` 字段声明内容所属学科，`applies_to` 字段声明适用的服务。`scope="mechanical"` 在默认书目集合上进一步按学科收窄。无书目匹配时返回 `没有书匹配 scope=...`，不会静默返回空结果。

**书目不在客户端固定。** 新增书籍只需在服务器建库并重启服务，开场白与 `search_book` 的 `books` 字段会相应更新。

## 2. 计算工具

| 工具 | 入参 | 返回值 |
|---|---|---|
| `search_formulas` | `query`（关键词，按空格分词后取交集；空则返回按书分组的章节索引） | 全局 id、book、book_title、名称、章节、书页、参数名及单位、返回单位、note（截到 120 字） |
| `calculate` | `formula_id`（全局 id）、`params`（键名与参数名一致） | value、unit、book、book_title、book_page、latex、validity、note、lookups、cite（含书名）、kb_version；参数不对时返回 params 签名 + latex + note + validity，便于就地改正重试 |
| `search_tables` | `query`（关键词，与 `search_formulas` 同一套分词；空则返回按书、按章的索引） | 全局 table_id、book、book_title、表号、名称、书页、键、列 |
| `lookup_table` | `table_id`（全局 id）、`key`（数值或字符串）、`column`（多列表必填） | value、unit、book、book_title、table_title（表名，不是书名）、book_page、note、warning、cite（含书名）、kb_version |

**全局 id。** 表号与公式 id 只在书内唯一，对外一律写成 `<book>:<local_id>`，如 `modern-pump-design:t8_9_k`。前缀就是 `book.yaml` 的 slug，与检索结果的 `book` 字段、`read_page` 的 `book` 参数同名同值。少写前缀返回 `reason="missing_book_prefix"` 并给出示例；前缀未登记返回 `reason="unknown_book"` 与可用书目。`lookups` 里的 `table_id` 同样是全局 id，因此任何一个系数都能脱离上下文复现。

**设置计算工具的原因。** 原书存在印刷错误，模型对检索所得的公式文本心算时会照抄错误结果，例如 p692 将 `0.48 × 9.6` 印为 `4.68`，正确值为 `4.61`。`calculate` 与 `lookup_table` 返回经 159 条公式断言、262 项表格自检（196 条单表断言、12 条跨表组合断言、54 张表的结构不变量）校验后的数值，并以 `warning` 字段说明原书印刷值与库内取值。完整勘误清单见 [公式](../data/formulas.md)。

**为什么页面优先于目录。** 模型的常规路径是「检索 → 读页 → 算」，此时它已经掌握 `book` 与 `book_page`，页面结果里的 `scripted` 直接给出本页可算的公式与表，既准确又省一次调用。`search_formulas` / `search_tables` 只解决「按概念找有没有脚本化资产」，空 `query` 返回章节索引以控制体积（94 条公式、54 张表不会一次吐出）。

**多词查询。** 两个搜索工具的 `query` 都按空格、顿号、逗号分词后取交集，并先滤除「计算」「公式」「值」等泛词，避免「扬程 计算」中的「计算」占据选择权重。若无同时命中的项，则退化为命中区分度最高的单个词，并在返回的 `hint` 字段中说明实际匹配方式。

**`lookups` 字段。** 部分公式内部会查表获取系数，例如 `motor_power` 查询表8-9 的 k 与表8-10 的 ηt。这些系数不出现在入参中，但结果依赖它们，因此一并返回：

```json
"lookups": [
  {"table_id": "modern-pump-design:t8_9_k",      "label": "表8-9",  "key": 16.24, "value": 1.15, "book_page": 247},
  {"table_id": "modern-pump-design:t8_10_eta_t", "label": "表8-10", "key": "直联传动", "value": 1.0, "book_page": 247}
]
```

缺少该字段时，模型只能凭记忆填写系数值，等于将可核实的数值降级为推测。

## 3. 服务端回答规则

规则开头的「适用性」一节先判断是否需要调用，其余分检索、计算、出处标注、表达、典型路径五部分：前两部分约束工具调用，后两部分约束输出。完整文本见 `server/pump/server.py` 的 `_RULES` 常量，此处只列要点。

**提示词是常驻上下文。** DSH 将 `instructions` 拼成 `### MCP server: pump` 一节，作为 systemPrompt 的 `mcp:pump` section 注入每一轮（`@deepseek-ai/dsh-mcp-client` 的 `server-context.ts`），与相关性无关，连接成功即存在。DSH 默认上限为 32,768 字节（`maxInstructionBytes`），**超出会使整个连接启动失败，而非截断**，8 个工具一同消失。故体积须作为约束管理：当前约 6.4 KB，`tests/test_prompt.py` 卡在 16 KiB，并校验提示词点名的工具与公式 id 真实存在。

「该不该调用」分两处表述：`search_book` 的 description 陈述适用范围与反向边界（模型选择工具时所读的正是工具描述），instructions 的「适用性」仅作首屏判断。DSH 侧不按相关性过滤，故不存在「不该调用时自动隐藏工具」的机制。

### 3.1 适用性与检索、计算

| 部分 | 约束 |
|---|---|
| 适用性 | 仅泵阀的原理、选型、计算、结构、材料、密封、故障、试验适用；闲聊、致谢、复述上文数值及无关问题均不调用工具 |
| 一、检索 | 先 `search_book` 再作答；片段不足以回答或需要上下文时先用 `read_section`，只有给页码/只要某一页时才用 `read_page`；`book` 必填且只能取自检索结果，不得猜测；无关问题直接答复未涉及；追问涉及不同对象时重新检索 |
| 二、计算 | 页面 `scripted` 有公式/表时直接 `calculate` / `lookup_table`；按概念找资产用 `search_formulas` / `search_tables`；数值不得心算或推算；`scripted` 为空且无替代公式时说明未脚本化；`lookups` 与 `warning` 原样使用；判据类问题以 `calculate` 调用 `formula_id="<book>:seal_pv_check"` / `"<book>:shaft_safety_check"`，依其 `conclusion` 作答 |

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

**书内重复图号。** 同一本书里可能有两个同名插图（如 `图23-19` 与 `图23-19_2`）。此时 `get_figure` 返回 `reason="ambiguous_figure"` 与 `candidates`，按带后缀的 `fig_id` 重调即可。跨书不再存在歧义：`book` 必填，id 带前缀。

**未知书目。** `read_page`、`get_figure` 收到空 / 未登记 / 本服务不适用的 `book` 时，返回 `reason="unknown_book"` 与可用书目（`books`：每项含 `slug` 与 `title`），而不是空结果或内部异常。`read_section` 的书目前缀未登记时同样返回该错误，缺前缀则是 `reason="invalid_section_id"`；`calculate` / `lookup_table` 的前缀未登记时也返回 `unknown_book`，缺前缀是 `reason="missing_book_prefix"`，附一个按现有书目拼好的示例。`search_book` 遇到某本书索引不可用时只跳过该书，并在 `unavailable` 里报出原因，其余书的结果照常返回。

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
