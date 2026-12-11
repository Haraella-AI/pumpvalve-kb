# -*- coding: utf-8 -*-
"""泵知识库 MCP 服务

工具（8 个）：
  search_book      混合检索（子块），命中带该页已脚本化的公式 / 表
  read_page        读某本书的某一页，可按 offset/limit 续读
  read_section     读某一节的全文（从 chunk 拼全，按页标注）
  get_figure       按书 + 图号取插图
  search_formulas  跨书按关键词查公式（空 query 回章节索引）
  calculate        用全局 id 调公式
  search_tables    跨书按关键词查系数表（空 query 回章节索引）
  lookup_table     用全局 id 查表

id 约定：公式 id / 表号对外一律 ``<book>:<local_id>``，如
``modern-pump-design:t8_9_k``。页码与图号只在书内唯一，所以 read_page /
get_figure 必须带 book。

传输：
  默认 stdio（供 DSH 以子进程方式启动）
  --http 时监听 streamable-http
"""
import inspect
import json
import os
import re
import secrets
import sys

# 允许 `python server/pump/server.py` 与 `python -m server.pump.server` 两种跑法
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from mcp.server.mcpserver import MCPServer, Image  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from mcp.types import TextContent  # noqa: E402

from server.common import catalog, paths, version  # noqa: E402

_RULES = r"""使用规则

适用性（先判断是否需要调用）

· 适用：用户询问泵或阀门的原理、选型、计算、结构、材料、密封、故障、试验，且答复须
  以本库原文为依据时，以 search_book 为入口；涉及具体数值的，按检索结果的 scripted
  调 calculate 或 lookup_table。
· 不适用：闲聊、致谢、复述上文已给出的数值，以及与本库无关的软件、写作、行情、报价
  类问题，均不调用任何工具。若确属泵阀问题而检索无结果，则按规则 3 答复「知识库未
  涉及」。
· 同一次问答中不得重复检索同一问题；追问涉及不同泵型、参数或工况时，须以新问题重新
  检索。

一、检索
1. 泵阀问题应先调用 search_book，不得凭记忆作答。仅涉及机械（材料、强度、密封）或
   化工（介质、腐蚀）内容时，通过 scope 收窄学科范围。
2. 每条检索结果带 book（书目 slug）、book_page 与 section_id。读整页用 read_page(book=…,
   book_page=…)；需要整节上下文时用 read_section(section_id=…)；看图用 get_figure(book=…,
   fig_id=…)。book 必填，只能取自检索结果的 book 字段，不得凭印象填写。
3. 检索结果与问题无关时，应直接答复「知识库未涉及该内容」，不得以通用知识替代。
4. 命中只返回片段（不超过 900 字），不是整页也不是整节。片段不足以回答或需要上下文时，
   先用 read_section 读该节全文；只有用户明确给页码、或只需要某一页时才用 read_page。
   不要凭片段臆测上下文，也不要把不同页的内容当成一页。

二、计算
5. read_page / search_book 的 scripted 给出本页**已脚本化**的公式与表（空数组表示
   查过、没有；read_section 的 scripted 按页列出本节各页的）。有公式→
   calculate(formula_id=…, params=…)；有表→
   lookup_table(table_id=…, key=…, column=…)。id 直接用 scripted 里的全局 id，不必再查。
   公式条目带 params 签名、validity 口径与 note：note 是书上算例的代人数值、易错点和
   与相邻公式的先后关系，照它组参数，不要自己猜单位。
6. 只有「按概念找有没有脚本化公式 / 表」时才用 search_formulas / search_tables；
   空 query 返回按书分组的章节索引。它们只用于找 id，不用于列全书。
7. scripted 为空、也没有可替代的脚本化公式时，不得心算：应说明该页未脚本化，只给定性
   结论。
8. 离散选型（电机极数、传动方式、材料、口径）同样先 search_tables 查表；无对应表时，
   不得给出具体档位。
9. lookups 为公式内部查表所得的系数（如 k、ηt），引用时应采用其中的数值与页码；
   lookup_table 返回 warning 时须原样转述，并注明「书上印 X，本库按 Y」。
10. 判据类问题（密封能否适用、轴是否足够）须以 calculate 调用
    formula_id="<book>:seal_pv_check" 或 "<book>:shaft_safety_check"，依其 conclusion
    作答，不得自行比较。

三、出处标注
11. 凡依赖原文的论断，均应在句中括注来源，如「按扭矩确定泵轴最小直径（《现代泵理论
    与设计》第249页）」；有章节者一并写明，如「（《现代泵理论与设计》5.5 节，第91页）」。
    括注紧随论断、置于句号之前，同一论断只需一处。
12. 括注中的书名、章节、表号、图号与页码，须取自工具返回的字段，不得凭记忆填写：
    检索类结果用 book / book_title / chapter / section / book_page；calculate 与
    lookup_table 用 book / book_title / cite（lookup_table 的 table_title 是表名，
    不是书名）。书名为必写项，即使本库仅收录一本书；不得出现「第X章」一类占位符。
    不使用短码，也不在文末另设出处清单。
13. 公式与插图随文标注：独立公式写出后，于其后括注来源，如「（《现代泵理论与设计》
    第249页）」；原文有式号时可写出，式号只能取自原文，编号不确定时只写式子。插图内联
    于引用它的段落处，并在句中或图下括注「（《现代泵理论与设计》图6-26，第129页）」。
    一个回答用到几本书时，每条括注各写各的书名，不得用一本书的书名概括全部。
    read_section 插入的 [第N页] 是工具加的页码标记，不是原文，引用时略去。
14. 引用原文应使用摘录块：独占段落，块内只放原文，末行以「—— 《书名》章节，页码」
    署名；超过三行或 200 字时以「……」截断，解读另起一段。署名即出处，正文不再重复括注。

四、表达
15. 公式一律采用 LaTeX：行内公式以 $...$ 表示，且须在同一行内成对闭合；独立公式的
    起始与收尾 $$ 须各自独占一行（收尾 $$ 若落在行末，将被视为未闭合围栏，其后内容
    全部并入代码块）；不得以 ``` 包裹公式。calculate 返回的 latex 应原样嵌入。
16. 回答格式依问题性质确定，不套用固定模板：涉及数值时先给结论、再给代入过程；概念
    类问题以摘录或分点说明为主；多方案对比采用表格。内容较少时直接成段表述，不为套
    用格式增设标题，不写空节。
17. 多档位、多参数对照应采用 Markdown 表格：表头、分隔行、数据行各占一行，表格前后
    各留空行，不得与段落同行；单位写入表头或单元格。
18. 数值应采用工具返回值，保留与原书一致的有效数字，单位不得自行换算。

五、典型路径
  问「90 m³/h、50 m 该配多大电机」
    → search_book("电机功率") → read_section(section_id=…)
    → scripted 里有 motor_power → calculate(<book>:motor_power, …)
    （拿不准 id 时用 search_formulas(query="功率")）
  问「这本书的图和页」：read_page 的 book 取自检索结果；get_figure 用同一个 book。

学科范围：泵的基本理论、相似理论、汽蚀、选型与应用、试验、水力设计、轴向力平衡、
强度与临界转速、轴封、材料、典型结构。
"""


def _library() -> list:
    """本服务当前能用的书。书目由 books/*/book.yaml 决定，不在文案里写死。

    读坏了不该让服务起不来：返回空列表，由 preflight 报出真正的原因。
    结果进 ``_state`` 缓存：一次检索要为每条结果取书名，重复读 YAML 没有意义。
    新增书目仍要重启服务（``INSTRUCTIONS`` 在导入时生成），与文档一致。
    """
    if "library" not in _state:
        try:
            _state["library"] = catalog.select(applies_to="pump")
        except Exception:  # noqa: BLE001
            _state["library"] = []
    return _state["library"]


def _pump_slugs() -> list:
    """本服务可见的书目 slug。计算层按这个白名单解析，避免泵服务答出阀书的数。"""
    return [b.slug for b in _library()]


def _library_summary() -> list[dict]:
    return [{"slug": b.slug, "title": b.title, "domains": list(b.domains)} for b in _library()]


def _books_meta() -> list[dict]:
    """错误信息里报可用书目：slug 与书名都给，调用方按哪个写都能对回来。"""
    return [{"slug": b.slug, "title": b.title} for b in _library()]


# 进程内的惰性缓存：书目、整页/插图/页面资产索引、检索器。工具全是同步函数，事件循环
# 单线程，不存在并发写入；清空 ``_state`` 即整体失效（测试与热重载都靠它）。
_state: dict = {}


def _instructions() -> str:
    """开场白按实际收录的书生成——加书不用改这段文案，也不用改客户端。"""
    books = _library()
    if not books:
        head = "本服务提供泵与阀门设计知识的检索与计算。当前没有可用书目，请先建库。"
        return head + "\n\n" + _RULES

    lines = [f"本服务提供泵与阀门设计知识的检索与计算，当前收录 {len(books)} 本书："]
    for b in books:
        by = f"（{'、'.join(b.authors)}）" if b.authors else ""
        lines.append(f"  - 《{b.title}》{by}  slug={b.slug}")
    lines.append("书目由服务器端决定：每条检索结果、每次计算都带 book 与书名，新增书不需要"
                 "换客户端。公式 id 与表号对外一律带书目前缀（<book>:<id>）；页码与图号"
                 "只在书内唯一，read_page / get_figure 必须带 book。")
    return "\n".join(lines) + "\n\n" + _RULES


INSTRUCTIONS = _instructions()

VERSION = version.SERVICE_VERSION

# 单张图内联上限。本书 1,249 张插图最大 210 KB（中位 12 KB），4 MB 是给后续书的富余：
# 万一某本书的插图是整页扫描，宁可不发，也不要一次吐几 MB 的 base64。
MAX_INLINE_BYTES = 4 * 1024 * 1024


def _clip(text: str, limit: int):
    """按长度截断，但不切断公式 / 表格 / 图片这些原子单元。

    返回 ``(片段, 是否截断)``。中文按字符计，``limit`` 之外的调用方只关心
    “有没有被截断”——被切在 ``$$`` 或 ``<table>`` 中间会让下游渲染整段崩掉。

    裁剪点只左移、不右移：每收短一次都重新取 ``text[:cut]`` 再判。以前是先按
    表格收短、又按图片把切点推回去，结果留下半张表。
    """
    if len(text) <= limit:
        return text, False
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = limit

    changed = True
    while changed:
        changed = False
        head = text[:cut]
        if head.count("$$") % 2:                       # 公式：$$ 必须成对
            j = head.rfind("$$")
            if j > 0:
                cut, changed = j, True
        head = text[:cut]
        while head.count("<table") > head.count("</table>"):   # 表格：闭合标签不能缺
            j = head.rfind("<table")
            if j <= 0:
                break
            cut, changed = j, True
            head = text[:cut]
        head = text[:cut]
        j = head.rfind("![](")                         # 图片：![](...) 必须完整
        if j != -1 and ")" not in head[j:]:
            cut, changed = j, True
    return text[:cut].rstrip(), True


server = MCPServer(name="pump-kb", instructions=INSTRUCTIONS, version=VERSION)


_SEARCH_CACHE_MAX = 4


def _scope_key(scope: str) -> tuple:
    """scope 规范化：切词、去重、小写、排序。

    "mechanical,pump" 与 "pump, mechanical" 必须命中同一份检索器——每个
    Searcher 都会装载整份语料（全装还会加载一份向量模型），不能按字符串原样缓存。
    """
    return tuple(sorted({t.lower() for t in _terms(scope)}))


def _searcher(scope: str = ""):
    """按学科 scope 组装检索器；同一 scope 在进程内只建一次，最多保留 4 份。

    scope 为空 → 所有 applies_to 含 pump 的书（泵书 + 将来的材料/腐蚀手册）。
    scope="mechanical" → 再加学科过滤，只查讲机械的那几本。
    """
    from collections import OrderedDict  # noqa: PLC0415

    from server.common.search import Searcher  # noqa: PLC0415

    key = _scope_key(scope)
    cache = _state.setdefault("searches", OrderedDict())
    if key in cache:
        cache.move_to_end(key)
        return cache[key], list(key)

    books = catalog.select(domains=list(key) or None, applies_to="pump")
    if not books:
        return None, list(key)
    s = Searcher([b.slug for b in books])
    cache[key] = s
    while len(cache) > _SEARCH_CACHE_MAX:
        cache.popitem(last=False)
    return s, list(key)


class _UnknownBook(Exception):
    """调用方给了一个没登记的书目 slug / 书名，或没给。"""


def _resolve_book(book: str):
    """slug 或书名 → Book；空串与未知都抛 ``_UnknownBook``。

    book 会被拼进文件路径，所以必须先在书目登记里核实。同时接受书名：模型从
    正文里拿到的往往就是书名，直接报错只会多一轮重试。
    """
    raw = (book or "").strip().strip("《》").strip()
    if not raw:
        raise _UnknownBook(
            "未指定书目。book 取自检索结果的 book 字段（或书名），不得省略")
    for b in _library():
        if b.slug == raw or b.title == raw:
            return b
    raise _UnknownBook(f"未登记的书目 {raw!r}，现有："
                       f"{', '.join(f'{b.slug}（《{b.title}》）' for b in _library()) or '（空）'}")


def _resolve_or_error(book: str):
    """(Book, 错误 JSON)。"""
    try:
        return _resolve_book(book), None
    except _UnknownBook as e:
        return None, json.dumps({"error": str(e), "reason": "unknown_book",
                                 "books": _books_meta()}, ensure_ascii=False)


def _jsonl_by(path, key: str) -> dict:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            out[r[key]] = r
    return out


def _pages(slug: str) -> dict:
    """整页索引。

    与插图分开缓存：读一段页面文本不该因为 ``figures.jsonl`` 缺失而失败，
    反过来也一样——两者是独立的建库产物。
    """
    key = ("pages", slug)
    if key not in _state:
        _state[key] = {"slug": slug,
                       "pages": _jsonl_by(paths.pages_path(slug), "book_page")}
    return _state[key]


def _figures(slug: str) -> dict:
    """插图索引（不含 PNG 本身）。"""
    key = ("figures", slug)
    if key not in _state:
        _state[key] = {"slug": slug,
                       "figures": _jsonl_by(paths.figures_index_path(slug), "fig_id")}
    return _state[key]


def _sections(slug: str) -> dict:
    """节索引：按 ``slug:key`` 里的 key 查。

    ``sections.jsonl`` 的 section_id 是 ``<book_id>:<key>``（如
    pump-guan-2011:5.5），而对外 id 用 slug（modern-pump-design:5.5），
    所以这里只认 key，前缀由调用方换算。
    """
    key = ("sections", slug)
    if key not in _state:
        by_key = {}
        for sid, rec in _jsonl_by(paths.sections_path(slug), "section_id").items():
            by_key[str(sid).split(":", 1)[-1]] = rec
        _state[key] = {"slug": slug, "by_key": by_key}
    return _state[key]


def _book_or_error(slug: str, loader):
    """(数据, 错误 JSON)：把“书的数据读不出来”变成人话，而不是堆栈。"""
    try:
        return loader(slug), None
    except (OSError, ValueError) as e:
        return None, json.dumps({
            "error": f"书目 {slug!r} 的数据读不出来：{e}",
            "book": slug, "reason": "unreadable_book",
        }, ensure_ascii=False)


def _assets(slug: str) -> dict:
    """页面资产索引：{book_page: {"formulas": [...], "tables": [...]}}。

    只收已脚本化的公式与表。read_page / search_book 用它回答“这一页能不能算”，
    所以每一条都带全局 id 与调用所需的签名 / 键列，外加 ``note``——书上算例的
    代人数值与易错点。没有 note，模型看到 ``name="平衡孔平衡力 A"`` 只能猜这式子
    是干什么用的；有 note 就能照着同一页的例题组参数，并在调用前避开印错的式子。
    """
    key = ("assets", slug)
    if key in _state:
        return _state[key]

    KB = _kb()
    idx: dict = {}

    def bucket(page):
        return idx.setdefault(page, {"formulas": [], "tables": []})

    for f in KB.list_formulas(books=[slug], with_params=True):
        bucket(f["book_page"])["formulas"].append({
            "id": f["id"], "name": f["name"], "params": f.get("params") or [],
            "returns": f.get("returns", ""), "validity": f.get("validity", ""),
            "note": f.get("note", ""),
        })
    for t in KB.list_tables(books=[slug]):
        bucket(t["book_page"])["tables"].append({
            "id": t["table_id"], "label": t["label"], "title": t["title"],
            "key": t.get("key", ""), "columns": t.get("columns", []),
        })
    _state[key] = idx
    return idx


def _scripted(slug: str, page: int) -> dict:
    """这一页的已脚本化资产；没有也返回空数组，表示“查过、没有”。

    返回副本：调用方会把它嵌进响应，就地改写不该污染进程内缓存。
    """
    a = _assets(slug).get(page)
    if not a:
        return {"formulas": [], "tables": []}
    return {"formulas": [dict(f) for f in a["formulas"]],
            "tables": [dict(t) for t in a["tables"]]}


def _chunks(slug: str) -> dict:
    """按 chunk_id 取块文本，给 read_section 拼节全文用。"""
    key = ("chunks", slug)
    if key not in _state:
        _state[key] = {"slug": slug,
                       "chunks": _jsonl_by(paths.chunks_path(slug), "chunk_id")}
    return _state[key]


def _drop_overlap(prev: str, nxt: str) -> tuple:
    """去掉相邻块的重复开头，返回 (文本, 是否去掉)。

    ``rechunk.py`` 装箱时把上一块最后一个单元（≤200 字）复制到下一块开头，
    拼节全文时不去掉会让同一句出现两次。
    """
    m = min(200, len(prev), len(nxt))
    for k in range(m, 9, -1):
        if prev[-k:] == nxt[:k]:
            return nxt[k:], True
    return nxt, False


def _section_text(slug: str, rec: dict) -> dict:
    """拼出节全文，并在每个页边界插入 ``[第N页]`` 标记。

    不用 ``sections.jsonl`` 里的 ``text``：它在建库时被截到 3,000 字。块的
    ``chunk_ids`` 是完整的，拼起来才是整节。

    ``chunk_ids`` 里查不到的块记进 ``missing``：语料与 sections.jsonl 不同步时
    正文会缺一段，这必须让调用方看见，不能当成"这一节本来就短"。
    """
    key = ("sectiontext", slug, rec["section_id"])
    if key in _state:
        return _state[key]

    chunks = _chunks(slug)["chunks"]
    parts, pages, spans, missing = [], [], [], []
    pos, page, prev = 0, None, None
    for cid in rec.get("chunk_ids") or []:
        c = chunks.get(cid)
        if not c:
            missing.append(cid)
            continue
        p = c["book_page"]
        txt = c["text"]
        dropped = False
        if prev is not None:
            txt, dropped = _drop_overlap(prev, txt)
        if p != page:
            marker = f"\n\n[第{p}页]\n\n" if parts else f"[第{p}页]\n\n"
            parts.append(marker)
            pos += len(marker)
            pages.append(p)
            spans.append({"book_page": p, "start": pos})
            page = p
        else:
            sep = "" if (dropped and txt.startswith("\n")) else "\n"
            parts.append(sep)
            pos += len(sep)
        parts.append(txt)
        pos += len(txt)
        spans[-1]["end"] = pos
        prev = c["text"]

    out = {"text": "".join(parts), "pages": pages, "spans": spans, "missing": missing}
    _state[key] = out
    return out


def _title_of(slug: str) -> str:
    for b in _library():
        if b.slug == slug:
            return b.title
    return slug


_FIG_TRANS = str.maketrans({" ": "", "—": "-", "–": "-", "－": "-", "一": "-"})
_FIG_SUFFIX = re.compile(r"_\d+$")


def _norm_fig_id(fig_id) -> str:
    """图号归一：去空格，各种破折号（含 OCR 常见的“一”）统一成 ASCII 连字符。"""
    return str(fig_id).translate(_FIG_TRANS)


def _fig_lookup(d, key: str):
    """(命中的图, 歧义候选)。

    只做“规范化后相等”匹配，再用重复图号的后缀（``图1-1_2``）作为兜底；
    绝不拿子串去猜——``图3-2`` 与 ``图3-20`` 是两个不同的图。
    """
    norm = _norm_fig_id(key)
    for k, v in d["figures"].items():
        if _norm_fig_id(k) == norm:
            return v, []
    base = _FIG_SUFFIX.sub("", norm)
    hits = [v for k, v in d["figures"].items()
            if _FIG_SUFFIX.sub("", _norm_fig_id(k)) == base]
    if len(hits) == 1:
        return hits[0], []
    return None, hits


@server.tool()
def search_book(query: str, top_k: int = 5, scope: str = "") -> str:
    """检索知识库原文（可跨多本书，按 RRF 融合各书排名）。

    返回若干条证据，每条含书、章节、书页码、片段（不超过 900 字），以及
    scripted——该页已脚本化的公式与表（空数组表示查过、没有）。有 scripted 就不必
    再查 id，直接 calculate / lookup_table；片段不够时用 read_section 读整节，
    只有用户明确给页码、或只需要某一页时才用 read_page。

    scripted 的每条公式带 params 签名、validity 口径与 note：note 记的是书上算例的
    代人数值、易错点和与相邻公式的先后关系（如 H_p 既是盖板力也是泄漏量的输入）。
    组参数前先看 note，不必自己猜单位或代入顺序。

    用于回答泵与阀门专业问题：理论、计算、选型、结构、故障、材料等。

    不适用于：与泵阀无关的软件、写作、行情、报价类问题，以及与用户的闲聊；上文已给出
    的数值，不应为复述而再次检索。

    Args:
        query: 检索词或问题，中文，尽量包含专业术语（如"汽蚀余量 计算"）。
        top_k: 返回条数，1-8，默认 5。
        scope: 限定学科，逗号分隔，如 "mechanical"；留空则查本服务适用的全部书目。
    """
    try:
        s, domains = _searcher(scope)
    except Exception as e:  # noqa: BLE001  索引全坏时给一条人话，别冒 MCP 堆栈
        return json.dumps({
            "error": f"检索不可用：{e}",
            "reason": "index_unavailable",
            "hint": "重跑 python -m pipeline.run --stages index --bm25-only",
        }, ensure_ascii=False)
    if s is None:
        return json.dumps({
            "error": f"没有书匹配 scope={scope!r}",
            "hint": "去掉 scope 重试，或检查 book.yaml 的 domains / applies_to",
        }, ensure_ascii=False)
    try:
        k = int(top_k)
    except (TypeError, ValueError):
        return json.dumps({"error": "top_k 必须是 1–8 的整数", "top_k": top_k},
                          ensure_ascii=False)
    k = max(1, min(k, 8))
    try:
        hits = s.search(query, k)
    except Exception as e:  # noqa: BLE001  索引损坏 / 维度不匹配都在这里收口
        return json.dumps({"error": f"检索失败：{e}", "reason": "search_failed"},
                          ensure_ascii=False)
    titles = {b.slug: b.title for b in _library()}

    results = []
    for i, h in enumerate(hits, 1):
        c = h["chunk"]
        text, cut = _clip(c["text"], 900)
        pid = c.get("parent_id") or ""
        results.append({
            "rank": i,
            "book": h["book"],
            "book_title": titles.get(h["book"], h["book"]),
            "chapter": c["chapter"],
            "section": c["section"],
            "section_id": f"{h['book']}:{pid.split(':', 1)[-1]}" if pid else "",
            "book_page": c["book_page"],
            "content_type": c.get("content_type", "mixed"),
            "text": text,
            "truncated": cut,
            "scripted": _scripted(h["book"], c["book_page"]),
        })
    out = {"query": query, "scope": domains or "all",
           "books": [u["slug"] for u in s.units], "mode": s.mode,
           "model_note": s.model_note,
           "count": len(results), "results": results}
    if s.unavailable:
        # 某本书的索引坏了不影响其余书，但调用方必须知道「这本书这次没查」
        out["unavailable"] = s.unavailable
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def read_page(book: str, book_page: int, offset: int = 0, limit: int = 6000) -> str:
    """读取某本书某一页的整页原文。

    book 必填，取自检索结果的 book 字段（也接受书名）；book_page 是书页码，
    取自检索结果的 book_page 字段。前置页在语料里是 0 或负数（如 -11），
    检索结果给什么就原样传回来，不做符号限制；不在语料里的页报未找到。

    返回带 scripted：本页已脚本化的公式与表（空数组表示查过、没有）。非空即可直接
    calculate / lookup_table，不必再用 search_formulas / search_tables 找 id。公式条目
    带 params 签名、validity 口径与 note（书上算例的代人数值、易错点）。

    整页超过 limit 时按原子单元截断，用 next_offset 续读；整页未被截断时不要重复读。

    Args:
        book: 书目 slug 或书名，如 "modern-pump-design"。
        book_page: 书页码（印刷页码，整数；前置页可能为 0 或负数）。
        offset: 从本页第几个字符开始，默认 0；续读时传上一次的 next_offset。
        limit: 本次最多返回多少字，默认 6000，上限 20000。
    """
    b, err = _resolve_or_error(book)
    if err:
        return err
    try:
        page = int(book_page)
    except (TypeError, ValueError):
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)
    if page != book_page:
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)
    try:
        off = int(offset)
        lim = int(limit)
    except (TypeError, ValueError):
        return json.dumps({"error": "offset / limit 必须是整数",
                           "offset": offset, "limit": limit}, ensure_ascii=False)
    if off < 0 or lim < 1 or lim > 20000:
        return json.dumps({"error": "offset 需 ≥0，limit 需在 1–20000 之间",
                           "offset": off, "limit": lim}, ensure_ascii=False)

    d, err = _book_or_error(b.slug, _pages)
    if err:
        return err
    p = d["pages"].get(page)
    if not p:
        return json.dumps({"error": "未找到该页", "book": b.slug, "book_page": page},
                          ensure_ascii=False)

    full = p["text"]
    total = len(full)
    if off > total:
        return json.dumps({"error": f"offset 超出本页长度（共 {total} 字）",
                           "book": b.slug, "book_page": page, "total_chars": total},
                          ensure_ascii=False)
    text, cut = _clip(full[off:], lim)
    return json.dumps({
        "book": b.slug,
        "book_title": b.title,
        "book_page": p["book_page"],
        "pdf_page": p["pdf_page"],
        "text": text,
        "truncated": cut,
        "total_chars": total,
        "offset": off,
        "next_offset": off + len(text) if cut else None,
        "scripted": _scripted(b.slug, page),
    }, ensure_ascii=False)


@server.tool()
def read_section(section_id: str, offset: int = 0, limit: int = 6000) -> str:
    """读取某一节的全文（按页标注页码）。

    section_id 取自检索结果的 section_id 字段，形如
    "modern-pump-design:8.1.6"。节 id 只在书内唯一，所以书目前缀必填。

    对「片段读完了但上下文不够」用它：整节由 chunk 拼全（sections.jsonl 里的
    文本只存前 3,000 字，这里是全文），每个页边界带 [第N页] 标记，便于按页引用。
    [第N页] 是工具加的标记，不是原文，引用时略去。返回的 scripted 按页列出本节里
    已脚本化的公式与表（公式条目带 params、validity 与 note：书上算例的代人数值、
    易错点）；若 chunk_ids 与 chunks.jsonl 不同步，missing_chunks 会列出拼不进来的
    块（正文相应缺段），据此判断是否要重建索引。

    长节会按 limit 截断，用 next_offset 续读；用户明确给页码、或只需要某一页时
    用 read_page。

    Args:
        section_id: 全局节 id，形如 "modern-pump-design:8.1.6"。
        offset: 从本节全文第几个字符开始，默认 0；续读时传上一次的 next_offset。
        limit: 本次最多返回多少字，默认 6000，上限 20000。
    """
    raw = str(section_id or "").strip()
    book, sep, local = raw.partition(":")
    if not sep or not book or not local:
        return json.dumps({
            "error": f"节 id {raw!r} 缺少书目前缀",
            "reason": "invalid_section_id",
            "hint": "用 search_book 结果里的 section_id，形如 <book>:<节号>",
        }, ensure_ascii=False)
    if book not in _pump_slugs():
        return _unknown_book(book)
    b, err = _resolve_or_error(book)
    if err:
        return err
    d, err = _book_or_error(book, _sections)
    if err:
        return err
    sec = d["by_key"].get(local)
    if not sec:
        keys = list(d["by_key"])
        near = [f"{book}:{k}" for k in keys if local.split(".")[0] in k][:5]
        return json.dumps({
            "error": f"未找到节 {raw}",
            "reason": "unknown_section",
            "similar": near,
        }, ensure_ascii=False)
    try:
        off = int(offset)
        lim = int(limit)
    except (TypeError, ValueError):
        return json.dumps({"error": "offset / limit 必须是整数",
                           "offset": offset, "limit": limit}, ensure_ascii=False)
    if off < 0 or lim < 1 or lim > 20000:
        return json.dumps({"error": "offset 需 ≥0，limit 需在 1–20000 之间",
                           "offset": off, "limit": lim}, ensure_ascii=False)

    # 整节由 chunk 拼成，chunks.jsonl 缺失 / 坏掉同样只该回人话，不该冒堆栈
    s, err = _book_or_error(book, lambda slug: _section_text(slug, sec))
    if err:
        return err
    full = s["text"]
    total = len(full)
    if off > total:
        return json.dumps({"error": f"offset 超出本节长度（共 {total} 字）",
                           "section_id": f"{book}:{local}",
                           "total_chars": total}, ensure_ascii=False)

    # 切片落在一页中间时，补一个页码标记，续读时也知道自己在哪一页
    head = full[off:].lstrip()
    sp = next((x for x in s["spans"] if x["start"] <= off < x["end"]), None)
    if sp is None:
        sp = next((x for x in s["spans"] if x["start"] >= off), None)
    prefix = "" if head.startswith("[第") or not sp else f"[第{sp['book_page']}页]\n\n"
    text, cut = _clip(prefix + full[off:], lim)
    consumed = max(0, len(text) - len(prefix))
    scripted = []
    for page in s["pages"]:
        a = _scripted(book, page)
        if a["formulas"] or a["tables"]:
            scripted.append({"book_page": page, **a})
    out = {
        "section_id": f"{book}:{local}",
        "book": book,
        "book_title": b.title,
        "chapter": sec.get("chapter", ""),
        "section": sec.get("section", ""),
        "text": text,
        "truncated": cut,
        "total_chars": total,
        "offset": off,
        "next_offset": off + max(consumed, 1) if cut else None,
        "pages": s["pages"],
        "scripted": scripted,
    }
    if s["missing"]:
        # chunk_ids 与 chunks.jsonl 不同步：正文缺段必须报出来，而不是当成"节就这么长"
        out["missing_chunks"] = s["missing"]
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def get_figure(book: str, fig_id: str,
               inline: bool = True) -> list[TextContent | Image]:
    """按书名 + 图号查询插图，并把图片本身一并返回。

    book 必填：图号只在书内唯一，正文里的「图19—2」不携带书名，所以要成对传。
    book 取自 read_page / search_book 结果的 book 字段；book_page 不是本工具的入参。

    仅在需要查看图形本身时调用：题注无法呈现结构细节，取得图形后应以图形内容为准，不得
    依据题注推断。

    服务器部署时"路径"对本机毫无意义（图在服务器的 books/ 下），所以默认直接内联 PNG，
    客户端拿到的就是能看的那张图。题注、书页码、尺寸仍在同一条文本块里，供引用。

    Args:
        book: 书目 slug 或书名，如 "modern-pump-design"。
        fig_id: 图号，如 "图6-26"；也接受带空格、长破折号（图6—26）的写法。
        inline: 默认 true 内联图片；客户端不能显示图片、或只想取题注时传 false。
    """
    b, err = _resolve_or_error(book)
    if err:
        return [TextContent(type="text", text=err)]
    d, err = _book_or_error(b.slug, _figures)
    if err:
        return [TextContent(type="text", text=err)]

    key = _norm_fig_id(fig_id)
    fig, amb = _fig_lookup(d, key)
    if amb:
        return [TextContent(type="text", text=json.dumps({
            "error": "这个图号在这本书里有多个同名插图（重复图号），请用带后缀的 fig_id 指定",
            "reason": "ambiguous_figure",
            "fig_id": fig_id,
            "book": b.slug,
            "candidates": [{"book": b.slug, "book_title": b.title,
                            "fig_id": r["fig_id"], "caption": r.get("caption", ""),
                            "book_page": r.get("book_page")} for r in amb],
        }, ensure_ascii=False))]
    if not fig:
        return [TextContent(type="text", text=json.dumps({
            "error": "未找到该图", "fig_id": fig_id, "book": b.slug},
            ensure_ascii=False))]

    png = paths.figures_path(b.slug) / os.path.basename(str(fig["path"]))
    meta = {"inlined": False}
    block = None
    if inline and png.exists():
        size = png.stat().st_size
        if size <= MAX_INLINE_BYTES:
            meta = {"inlined": True, "mime_type": "image/png", "bytes": size}
            block = Image(path=png)
        else:
            meta = {"inlined": False,
                    "reason": f"图片 {size / 1e6:.1f} MB 超过内联上限 "
                              f"{MAX_INLINE_BYTES / 1e6:.0f} MB"}
    elif inline:
        meta = {"inlined": False, "reason": "图片文件不存在"}

    text = json.dumps({**fig, "book": b.slug, "book_title": b.title,
                       "image": meta}, ensure_ascii=False)
    return [TextContent(type="text", text=text)] + ([block] if block else [])


@server.tool()
def search_formulas(query: str = "") -> str:
    """跨书按关键词查可算公式，返回全局 id、书页与参数签名。

    只在「按概念找有没有脚本化公式」时调用；日常计算不必用它——read_page /
    search_book 的 scripted 已经给出本页的公式 id。

    条目自带 book（书目 slug）与 book_title；空 query 返回按书分组的章节索引。

    Args:
        query: 关键词，匹配 id、名称、备注，如"汽蚀""轴径""效率""流速"。
    """
    return json.dumps(_list_formulas(query), ensure_ascii=False)


@server.tool()
def calculate(formula_id: str, params: dict) -> str:
    """调用一个公式算出数值，返回结果、单位、书页码和原式。

    formula_id 用全局 id（形如 "modern-pump-design:shaft_power"），取自
    read_page / search_book 的 scripted，或 search_formulas 的返回。参数名取自同一条
    返回值里的 params（自带单位，如 q_m3s、n_rpm、h_m）；参数有误时，返回值中的
    params 即为签名，并附 latex、note 与 validity，据此重试。不得依据公式文本自行
    心算——书本印刷值可能存在错误，应以工具返回值为准。

    返回中的 note 是书上算例的代人数值与易错点，可用来核对自己的口径是否与书一致。

    返回中的 book 是公式所属书目，book_title 是书名；cite 已含书名、章节与页码，可直接
    用于括注。

    判据类问题（密封能否适用、轴是否足够）无独立工具，须以 formula_id 为
    "seal_pv_check" / "shaft_safety_check" 的全局 id 调用本工具，依其 conclusion 作答。

    返回中的 lookups 为公式内部查表所得的系数（如 motor_power 的 k、ηt），未出现在入参中，
    但结果依赖之。引用这些系数时，应采用 lookups 中的数值与页码，不得凭记忆填写。

    Args:
        formula_id: 全局公式 id，形如 "modern-pump-design:shaft_power"。
        params: 参数字典，键名必须与签名中的参数名完全一致，如 {"q_m3s": 0.025, "h_m": 30}。
    """
    KB = _kb()
    books = _pump_slugs()
    formula_id = str(formula_id or "").strip()
    book, sep, local = formula_id.partition(":")
    if not sep or not book or not local:
        return json.dumps({
            "error": f"公式 id {formula_id!r} 缺少书目前缀",
            "reason": "missing_book_prefix",
            "example": f"{books[0]}:{formula_id}" if books else "",
            "hint": "用 search_formulas 或页面 scripted 里的全局 id（<book>:<id>）",
        }, ensure_ascii=False)
    if book not in books:
        return _unknown_book(book)
    if book not in KB.ENGINES:
        return json.dumps({
            "error": f"书目 {book!r} 没有可用的计算引擎"
                     + (f"：{KB.UNAVAILABLE[book]}" if book in KB.UNAVAILABLE else ""),
            "reason": "unavailable_book",
        }, ensure_ascii=False)
    try:
        eng, item = KB.resolve_formula(formula_id, books)
    except KeyError:
        near = [f["id"] for f in KB.list_formulas(books=books)
                if local.lower() in f["local_id"].lower()][:8]
        return json.dumps({
            "error": f"未知公式 {formula_id}",
            "reason": "unknown_formula",
            "hint": "用 search_formulas 查 id",
            "similar": near,
        }, ensure_ascii=False)
    if not isinstance(params, dict):
        return json.dumps({"error": "params 必须是对象，如 {\"q_m3s\": 0.025, \"h_m\": 30}"},
                          ensure_ascii=False)
    try:
        out = eng.calculate(local, **params)
    except TypeError as e:
        return json.dumps({
            "error": f"参数不对：{e}",
            "params": _sig(item),
            "validity": item.validity,
            "latex": item.latex,
            "note": item.note,
        }, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": str(e), "formula_id": formula_id,
                           "params": _sig(item), "validity": item.validity,
                           "latex": item.latex, "note": item.note},
                          ensure_ascii=False)
    if isinstance(out["value"], tuple):
        out["value"] = list(out["value"])
    # 公式 id 与内部查表的表号统一由 compute 改写成全局 id，服务端不再各拼一遍
    out = KB.globalize(out, formula_id)
    out["book_title"] = _title_of(item.book)
    out["cite"] = f"《{_title_of(item.book)}》{item.chapter}，第{item.book_page}页"
    out["kb_version"] = version.kb_version(item.book)
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def search_tables(query: str = "") -> str:
    """跨书按关键词查系数表，返回全局 id、书页、键与列。

    只在「按概念找有没有脚本化系数表」时调用；日常查值不必用它——read_page /
    search_book 的 scripted 已经给出本页的表 id。已知 table_id 时直接 lookup_table。

    条目自带 book 与 book_title；空 query 返回按书、按章的分组索引。

    Args:
        query: 关键词，匹配表号、名称，如"效率""余量""pv""填料"。
    """
    return json.dumps(_list_tables(query), ensure_ascii=False)


@server.tool()
def lookup_table(table_id: str, key: str | float, column: str = "") -> str:
    """按表查值。table_id 用全局 id（形如 "modern-pump-design:t8_9_k"）。

    本工具仅取系数，不作算术运算：数值计算应使用 calculate。

    三种表型：
    - 区间表（range）：给定值落在某档，如 P=90 kW → 表8-9 → k=1.10
    - 插值表（interp）：给定值在表内两点之间，线性插值，如 Q=45 → 表8-3 → 74.35%
    - 精确表（exact）：离散键精确匹配，如材料"45 钢"、传动方式"三角皮带传动"

    超出表格覆盖范围会直接报错，不要外推。

    返回中 book 是表所属书目，book_title 是书名，table_title 是表名（不是书名）；
    cite 已含书名、表号与页码，可直接用于括注。

    Args:
        table_id: 全局表 id，形如 "modern-pump-design:t8_9_k"。
        key: 查表键，数值或字符串（依表而定）。
        column: 列名，多列表必须给（如"电动机"）；单列表可省略。
    """
    KB = _kb()
    books = _pump_slugs()
    table_id = str(table_id or "").strip()
    book, sep, local = table_id.partition(":")
    if not sep or not book or not local:
        return json.dumps({
            "error": f"表 id {table_id!r} 缺少书目前缀",
            "reason": "missing_book_prefix",
            "example": f"{books[0]}:{table_id}" if books else "",
            "hint": "用 search_tables 或页面 scripted 里的全局 id（<book>:<id>）",
        }, ensure_ascii=False)
    if book not in books:
        return _unknown_book(book)
    if book not in KB.ENGINES:
        return json.dumps({
            "error": f"书目 {book!r} 没有可用的计算引擎"
                     + (f"：{KB.UNAVAILABLE[book]}" if book in KB.UNAVAILABLE else ""),
            "reason": "unavailable_book",
        }, ensure_ascii=False)
    try:
        eng, tab = KB.resolve_table(table_id, books)
    except KeyError:
        similar = [r["table_id"] for r in KB.list_tables(books=books)
                   if local.lower() in r["local_id"].lower()][:5]
        return json.dumps({"error": f"未知表 {table_id}",
                           "reason": "unknown_table",
                           "hint": "用 search_tables 查 id",
                           "similar": similar},
                          ensure_ascii=False)
    try:
        # 键的转型也在这里做：数值表收到 "abc" 只该回一条人话，
        # 不该让 ValueError 冒成 MCP 层的堆栈
        out = eng.lookup(local, _coerce_key(tab, key), column or None)
    except Exception as e:  # noqa: BLE001
        return json.dumps({
            "error": str(e),
            "table": f"{tab['label']} {tab['title']}",
            "key_name": tab['key']['name'], "key_unit": tab['key']['unit'],
            "columns": [c['name'] for c in tab['cols']],
            "note": tab.get('note', ''),
        }, ensure_ascii=False)
    out["table_id"] = table_id
    out["table_title"] = out.pop("title", tab["title"])
    out["book_title"] = _title_of(out["book"])
    out["cite"] = f"《{out['book_title']}》{tab['label']}，第{tab['book_page']}页"
    out["kb_version"] = version.kb_version(out["book"])
    return json.dumps(out, ensure_ascii=False)


def _kb():
    """计算资产总入口：compute 包发现各书引擎，这里只取一次。"""
    if "kb" not in _state:
        import compute as KB  # noqa: PLC0415

        _state["kb"] = KB
    return _state["kb"]


def _sig(f):
    """参数签名，带单位：q_m3s, h_m, n_rpm=2950"""
    out = []
    for name, p in inspect.signature(f.fn).parameters.items():
        out.append(name if p.default is inspect.Parameter.empty else f"{name}={p.default:g}"
                   if isinstance(p.default, (int, float)) else f"{name}={p.default}")
    return out


def _unknown_book(book: str) -> str:
    """本服务没收录的书目：报出可用书目（slug 与书名），别让调用方去猜。"""
    return json.dumps({
        "error": f"本服务没有收录书目 {book!r}",
        "reason": "unknown_book",
        "books": _books_meta(),
    }, ensure_ascii=False)


def _brief(f: dict):
    """search_formulas 的条目：compute 给的 dict 摘要 + 书名。

    注意 compute.list_formulas 返回的是 dict（不是 Formula 对象）：服务端只能按
    字段取值，不能点属性——两边各写一套取法就是崩溃的来源。
    """
    return {
        "id": f["id"], "book": f["book"], "book_title": _title_of(f["book"]),
        "name": f["name"], "chapter": f["chapter"], "book_page": f["book_page"],
        "params": f.get("params") or [], "returns": f.get("returns", ""),
        "note": (f.get("note") or "")[:120],
    }


def _rank(f: dict, q):
    """0=id 命中，1=名称命中，2=只在备注/适用条件里出现，9=不命中。"""
    q = q.strip().lower()
    if not q:
        return 9
    if q in (f.get("local_id") or "").lower():
        return 0
    if q in f["name"].lower():
        return 1
    if q in (f.get("note") or "").lower() or q in (f.get("validity") or "").lower():
        return 2
    return 9


def _terms(query: str) -> list:
    """按空白和中文顿号/逗号/斜杠切词，多词之间取"与"。"""
    return [t for t in re.split(r"[\s,，、/;；]+", str(query or "").strip()) if t]


# 泛词不该参与匹配：用户写"扬程 计算"时意图是"扬程"，不是"计算"
_STOP = {"计算", "求", "算", "如何", "怎么", "怎样", "公式", "方法", "值", "多少",
         "什么", "的", "和", "与", "及", "选", "选择", "查", "表", "一下"}


def _query_terms(query: str) -> list:
    raw = _terms(query)
    kept = [t for t in raw if t not in _STOP]
    return kept or raw


def _book_counts(items: list, key: str) -> tuple:
    """清单模式的书籍汇总：books 去重，by_book 给每本条数。"""
    by = {}
    for it in items:
        by[it[key]] = by.get(it[key], 0) + 1
    return sorted(by), by


def _list_formulas(query: str = ""):
    KB = _kb()
    # 参数签名由 compute 附带（with_params）：服务端不再自己翻 Formula 对象
    items = KB.list_formulas(books=_pump_slugs(), with_params=True)

    hint = None
    if query:
        terms = _query_terms(query)
        scored = []
        for f in items:
            rs = [_rank(f, t) for t in terms]
            if all(r < 9 for r in rs):          # 每个词都命中
                scored.append((f, max(rs)))
        if not scored and len(terms) > 1:
            # 没有交集时，退到最有区分度的那一个词：先看谁在"名称"里命中得多，
            # 再看命中总数少的（"计算""公式"这种泛词不该抢到选择权）
            per = []
            for t in terms:
                hits = [(f, _rank(f, t)) for f in items if _rank(f, t) < 9]
                if hits:
                    name_hits = sum(1 for _, r in hits if r <= 1)
                    per.append((-name_hits, len(hits), t, hits))
            if per:
                per.sort()
                _, _, t, hits = per[0]
                scored = hits
                hint = f"没有同时含「{'」「'.join(terms)}」的公式，已按「{t}」匹配"
        # 单个词且 id/名称已命中时，丢掉只在备注里出现的噪声
        if len(terms) == 1 and any(r <= 1 for _, r in scored):
            scored = [(f, r) for f, r in scored if r <= 1]
        # 中文子串不通用的兜底：如"轴径" 匹配不到 "轴最小直径"，退化为逐字包含。
        # 已有 id 命中时不做兜底——否则 "ns" 会从 2 条精确结果膨胀到 50 多条。
        if (len(scored) < 3 and not any(r == 0 for _, r in scored)
                and len(query.strip()) >= 2):
            chars = [c for c in query.strip() if not c.isspace()]
            seen = {id(f) for f, _ in scored}
            for f in items:
                if id(f) in seen:
                    continue
                local = f.get("local_id") or ""
                if all(c in f["name"] for c in chars):
                    scored.append((f, 1))          # 名称逐字命中，优先于备注命中
                elif all(c in (local + f["name"] + (f.get("note") or "")) for c in chars):
                    scored.append((f, 6))
        scored.sort(key=lambda t: (t[1], t[0]["id"]))
        items = [f for f, _ in scored]

    if not query:
        # 只给章节索引，不一次吐 94 条；按书分组，两本书的第8章不混成一行
        groups = {}
        for f in items:
            g = groups.setdefault((f["book"], f["chapter"]), {"count": 0, "examples": []})
            g["count"] += 1
            if len(g["examples"]) < 4:
                g["examples"].append(f'{f["local_id"]}({f["name"]})')
        return {
            "mode": "章节索引",
            "total": len(items),
            "books": sorted({b for b, _ in groups}),
            "chapters": [
                {"book": b, "book_title": _title_of(b), "chapter": ch,
                 "count": g["count"], "e.g.": "、".join(g["examples"])}
                for (b, ch), g in sorted(
                    groups.items(),
                    key=lambda kv: (kv[0][0],
                                    int(''.join(c for c in kv[0][1] if c.isdigit()) or 0)))
            ],
            "next": "用 query='效率' 收窄；或读页面，scripted 里有全局 id",
        }

    if not items:
        return {"count": 0, "hint": "没有匹配的公式，换个关键词；空 query 可看章节索引"}

    books, by_book = _book_counts(items, "book")
    out = {"mode": "清单", "count": len(items), "books": books, "by_book": by_book,
           "formulas": [_brief(f) for f in items]}
    if hint:
        out["hint"] = hint
    return out


_TID_CH = re.compile(r"^t(\d+)_")


def _table_chapter(row: dict) -> str:
    """表所属章：只认 local_id 的 ``t{章}_`` 前缀，不按页码推。

    这里曾有一段"page→章"的兜底表，那是把《现代泵》的页码布局写进了通用服务：
    第二本书表号不是 ``t<章>_`` 时会被安上一个本书的章号，``chapter`` 筛选
    于是静默给出错数据。查不到章就返回空串，让分组自然落到"未标注"。
    """
    m = _TID_CH.match(str(row.get("local_id") or ""))
    return m.group(1) if m else ""


def _table_hit(t: dict, term: str) -> bool:
    hay = " ".join([t.get("local_id") or "", t.get("label") or "", t.get("title") or ""])
    return term.lower() in hay.lower()


def _list_tables(query: str = ""):
    KB = _kb()
    items = KB.list_tables(books=_pump_slugs())

    if not query:
        groups = {}
        for t in items:
            ch = _table_chapter(t)
            g = groups.setdefault((t["book"], ch), {"count": 0, "examples": []})
            g["count"] += 1
            if len(g["examples"]) < 4:
                g["examples"].append(f'{t["local_id"]}({t["label"]} {t["title"]})')
        return {
            "mode": "章节索引",
            "total": len(items),
            "books": sorted({b for b, _ in groups}),
            "chapters": [
                {"book": b, "book_title": _title_of(b),
                 "chapter": f"第{ch}章" if ch else "未标注",
                 "count": g["count"], "e.g.": "、".join(g["examples"])}
                for (b, ch), g in sorted(
                    groups.items(),
                    key=lambda kv: (kv[0][0],
                                    int(kv[0][1]) if kv[0][1] else 0))
            ],
            "next": "用 query='余量' 收窄；或读页面，scripted 里有全局 id",
        }

    terms = _query_terms(query)
    hint = None
    scored = [t for t in items if all(_table_hit(t, x) for x in terms)]
    if not scored and len(terms) > 1:
        per = sorted((sum(1 for t in items if _table_hit(t, x)), x) for x in terms)
        per = [p for p in per if p[0]]
        if per:
            _, t = per[0]
            scored = [r for r in items if _table_hit(r, t)]
            hint = f"没有同时含「{'」「'.join(terms)}」的表，已按「{t}」匹配"
    if not scored:
        return {"count": 0, "hint": "没有匹配的表，换个关键词；空 query 可看章节索引"}

    for r in scored:
        r.pop("local_id", None)
        r["book_title"] = _title_of(r["book"])
    books, by_book = _book_counts(scored, "book")
    out = {"count": len(scored), "books": books, "by_book": by_book, "tables": scored}
    if hint:
        out["hint"] = hint
    return out


def _coerce_key(tab, key):
    """查询键按表型转换：数值表把 "90" 变成 90。"""
    if tab["kind"] in ("interp", "range"):
        try:
            return float(key)
        except (TypeError, ValueError):
            raise ValueError(f"{tab['label']} 的键是数值（{tab['key']['name']}），收到 {key!r}") from None
    # exact：先按原样匹配，再试数值
    xs = tab.get("xs") or []
    if key in xs:
        return key
    for conv in (float, int):
        try:
            v = conv(key)
        except (TypeError, ValueError):
            continue
        if v in xs:
            return v
    return key


def _arg(name: str, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def _transport_security() -> TransportSecuritySettings:
    """Host 白名单。默认关掉，而不是交给 SDK 按 host 自动决定。

    坑在这里：mcp 只要看到 host 是 127.0.0.1/localhost 就自动只放行 localhost，
    而部署形态是「Caddy 终结 TLS 后把原始 Host 转发进来」（见 deploy/Caddyfile 的
    header_up Host {host}）。照 deploy/pump-kb.service 那样绑 127.0.0.1，外部域名
    的请求会一律 421 Misdirected Request——服务健康、日志干净、就是调不通。

    服务本身有 Bearer 鉴权，且对外域名只有部署者知道，所以默认不按 Host 拦。
    真要白名单（比如防 DNS rebinding）就用 PUMP_KB_ALLOWED_HOSTS 显式列出，
    逗号分隔，支持 "pump.example.com" 与 "pump.example.com:443"。
    """
    allowed = [h.strip() for h in os.environ.get("PUMP_KB_ALLOWED_HOSTS", "").split(",")
               if h.strip()]
    if not allowed:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                     allowed_hosts=allowed)


class _Guard:
    """给 MCP 的 ASGI 应用套一层：Bearer 鉴权 + /healthz。

    纯 ASGI，不依赖额外框架（starlette 随 mcp 一起装）。
    鉴权只护 /mcp；/healthz 保持开放，给容器和反代做探活。
    """

    def __init__(self, app, token: str, mcp_path: str = "/mcp"):
        self.app = app
        self.token = token
        self.mcp_path = mcp_path

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        if path == "/healthz":
            from starlette.responses import JSONResponse  # noqa: PLC0415

            # 只回探活需要的最小信息：版本号与书目属指纹，不应对未鉴权方公开
            return await JSONResponse({"status": "ok"})(scope, receive, send)

        if self.token and path.startswith(self.mcp_path):
            header = ""
            for k, v in scope.get("headers", []):
                if k.lower() == b"authorization":
                    header = v.decode("latin-1")
                    break
            parts = header.split(None, 1)
            if not (len(parts) == 2 and parts[0].lower() == "bearer"
                    and secrets.compare_digest(parts[1], self.token)):
                from starlette.responses import JSONResponse  # noqa: PLC0415

                return await JSONResponse({"error": "unauthorized"},
                                          status_code=401)(scope, receive, send)

        return await self.app(scope, receive, send)


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_WEAK_TOKENS = {"change-me", "change-me-to-a-long-random-string", "changeme",
                "token", "dev", "test", "password"}


def _weak_token(token: str) -> bool:
    """占位/过短的 token 不允许在非环回地址上使用。"""
    return len(token) < 24 or token.strip().lower() in _WEAK_TOKENS


def main():
    from server.common import preflight  # noqa: PLC0415

    items = preflight.check()
    if "--check" in sys.argv:
        print(preflight.render(items))
        sys.exit(1 if preflight.fatal(items) else 0)
    if preflight.fatal(items):
        print(preflight.render(items), file=sys.stderr)
        print("\n环境不完整：按上面 -> 的提示补齐后重试（依赖见 scripts/bootstrap.ps1）。",
              file=sys.stderr)
        sys.exit(2)

    if "--http" not in sys.argv:
        server.run(transport="stdio")
        return

    import uvicorn  # noqa: PLC0415

    host = _arg("--host", "127.0.0.1")
    try:
        port = int(_arg("--port", "8848"))
    except ValueError:
        print(f"[pump-kb] --port 需要整数，收到 {_arg('--port', '')!r}", file=sys.stderr)
        sys.exit(2)
    token = (os.environ.get("PUMP_KB_TOKEN", "") or "").strip()

    # 对外监听必须 fail closed：没有 token、或 token 是占位/弱口令，直接拒绝启动。
    # 环回地址（本地调试、systemd 反代形态）不强制，方便本机自测。
    if host not in _LOOPBACK_HOSTS:
        if not token:
            print("[pump-kb] 拒绝启动：对外监听（--host %s）却没有设置 token。"
                  "请用 PUMP_KB_TOKEN 环境变量提供，或只绑 127.0.0.1 交给反向代理。" % host,
                  file=sys.stderr)
            sys.exit(2)
        if _weak_token(token):
            print("[pump-kb] 拒绝启动：对外监听的 token 过短或是占位值。"
                  "请生成至少 24 字符的随机 token（python -c \"import secrets;"
                  "print(secrets.token_urlsafe(32))\"）。", file=sys.stderr)
            sys.exit(2)

    # 无状态 + JSON 响应：每个请求独立，便于多副本与反代，也不依赖 SSE 长连接
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        host=host,
        transport_security=_transport_security(),
    )
    app = _Guard(app, token)

    print(f"[pump-kb] {VERSION}  http://{host}:{port}/mcp  "
          f"auth={'bearer' if token else 'none'}  health=/healthz", file=sys.stderr)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
