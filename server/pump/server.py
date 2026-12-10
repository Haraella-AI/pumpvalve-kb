# -*- coding: utf-8 -*-
"""泵知识库 MCP 服务

工具：
  search_book   混合检索（子块 + 父节）
  read_page     读取指定书页码的整页原文
  get_figure    查询插图（图号、题注、页码、文件路径）
  list_formulas 列出可算公式（按章 / 按关键词，不一次吐 90 条）
  calculate     调用公式，返回数值 + 页码 + 原式
  list_tables   列出可查系数表
  lookup_table  按表查值（区间 / 插值 / 精确）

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
  以本库原文为依据时，以 search_book 为入口；涉及具体数值的，再经 calculate 或
  lookup_table 求得。
· 不适用：闲聊、致谢、复述上文已给出的数值，以及与本库无关的软件、写作、行情、报价
  类问题，均不调用任何工具。若确属泵阀问题而检索无结果，则按规则 3 答复「知识库未
  涉及」。
· 同一次问答中不得重复检索同一问题；追问涉及不同泵型、参数或工况时，须以新问题重新
  检索。

一、检索
1. 泵阀问题应先调用 search_book，不得凭记忆作答。仅涉及机械（材料、强度、密封）或
   化工（介质、腐蚀）内容时，通过 scope 收窄学科范围。
2. 检索片段被截断或需查看整页原文时，调用 read_page；需要图形时调用 get_figure，并
   以图形内容为准，不得依据题注推断。两者的 book_page / fig_id 只在书内唯一：检索结果
   里来自哪本书，调用时就把那个 book 原样传回去。返回值给出 candidates 时，按其中的
   book 再调一次，不得挑第一个或凭印象猜。
3. 检索结果与问题无关时，应直接答复「知识库未涉及该内容」，不得以通用知识替代。

二、计算
4. 凡需得出具体数值，均须经 list_formulas → calculate 或 list_tables →
   lookup_table 调用，不得依据检索所得的公式文本心算、推算或补全；中间值（含「更换
   参数后如何」一类）亦须经由工具。
5. 本说明所列 formula_id（pump_efficiency、motor_power、motor_rated_speed、
   axial_pitch、seal_pv_check、shaft_safety_check）可直接 calculate，无须先
   list_formulas（其内部已查表，不得再手动 lookup_table）；参数有误时按返回的 params
   签名重试。其余公式仍须查取 id。
6. 离散选型（电机极数、传动方式、材料、口径）须先经 list_tables 查表，如极数至同步
   转速见表8-2；无对应表时，不得给出具体档位。
7. lookups 为公式内部查表所得的系数（如 k、ηt），引用时应采用其中的数值与页码；
   lookup_table 返回 warning 时须原样转述，并注明「书上印 X，本库按 Y」。
8. 判据类问题（密封能否适用、轴是否足够）须以 calculate 调用
   formula_id="seal_pv_check" 或 "shaft_safety_check"，依其 conclusion 作答，不得自行
   比较。

三、出处标注
9. 凡依赖原文的论断，均应在句中括注来源，如「按扭矩确定泵轴最小直径（《现代泵理论
   与设计》第249页）」；有章节者一并写明，如「（《现代泵理论与设计》5.5 节，第91页）」。
   括注紧随论断、置于句号之前，同一论断只需一处。
10. 括注中的书名、章节、表号、图号与页码，须取自工具返回的字段，不得凭记忆填写：
    检索类结果用 book / book_title / chapter / section / book_page；calculate 与
    lookup_table 用 book / book_title / cite（lookup_table 的 table_title 是表名，
    不是书名）。书名为必写项，即使本库仅收录一本书；不得出现「第X章」一类占位符。
    不使用短码，也不在文末另设出处清单。
11. 公式与插图随文标注：独立公式写出后，于其后括注来源，如「（《现代泵理论与设计》
    第249页）」；原文有式号时可写出，式号只能取自原文，编号不确定时只写式子。插图内联
    于引用它的段落处，并在句中或图下括注「（《现代泵理论与设计》图6-26，第129页）」。
    一个回答用到几本书时，每条括注各写各的书名，不得用一本书的书名概括全部。
12. 引用原文应使用摘录块：独占段落，块内只放原文，末行以「—— 《书名》章节，页码」
    署名；超过三行或 200 字时以「……」截断，解读另起一段。署名即出处，正文不再重复括注。

四、表达
13. 公式一律采用 LaTeX：行内公式以 $...$ 表示，且须在同一行内成对闭合；独立公式的
    起始与收尾 $$ 须各自独占一行（收尾 $$ 若落在行末，将被视为未闭合围栏，其后内容
    全部并入代码块）；不得以 ``` 包裹公式。calculate 返回的 latex 应原样嵌入。
14. 回答格式依问题性质确定，不套用固定模板：涉及数值时先给结论、再给代入过程；概念
    类问题以摘录或分点说明为主；多方案对比采用表格。内容较少时直接成段表述，不为套
    用格式增设标题，不写空节。
15. 多档位、多参数对照应采用 Markdown 表格：表头、分隔行、数据行各占一行，表格前后
    各留空行，不得与段落同行；单位写入表头或单元格。
16. 数值应采用工具返回值，保留与原书一致的有效数字，单位不得自行换算。

五、典型路径
  问「90 m³/h、50 m 该配多大电机」
    → list_formulas(query="功率") → calculate("shaft_power", …)
    → list_tables(query="余量") → lookup_table("t8_9_k", 轴功率)
  问「这本书的图和页」：search_book 的结果里带 book，read_page / get_figure 时原样传回；
  返回 candidates 时用它给出的 book 再调一次。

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


# 进程内的惰性缓存：书目、整页/插图索引、检索器。工具全是同步函数，事件循环单线程，
# 不存在并发写入；清空 ``_state`` 即整体失效（测试与热重载都靠它）。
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
                 "换客户端。页码、图号、表号只在书内唯一，几本书都有同一个号时返回 "
                 "candidates，按 book 指定即可。")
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
    """调用方给了一个没登记的书目 slug。"""


def _registered_slug(book: str = "") -> str:
    """核实书目登记并返回 slug；page/fig 的编号只在单本内有意义。

    slug 来自调用方，且会被拼进文件路径，所以必须先在书目登记里核实——
    否则 ``book="../../deploy"`` 这种输入等于让外部决定读哪个文件。
    """
    slug = book or paths.DEFAULT_BOOK
    try:
        catalog.get(slug)                    # 只认 books/<slug>/book.yaml 登记过的
    except KeyError as e:
        raise _UnknownBook(e.args[0]) from None
    return slug


def _jsonl_by(path, key: str) -> dict:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            out[r[key]] = r
    return out


def _pages(book: str = "") -> dict:
    """整页索引。

    与插图分开缓存：读一段页面文本不该因为 ``figures.jsonl`` 缺失而失败，
    反过来也一样——两者是独立的建库产物。
    """
    slug = _registered_slug(book)
    key = ("pages", slug)
    if key not in _state:
        _state[key] = {"slug": slug,
                       "pages": _jsonl_by(paths.pages_path(slug), "book_page")}
    return _state[key]


def _figures(book: str = "") -> dict:
    """插图索引（不含 PNG 本身）。"""
    slug = _registered_slug(book)
    key = ("figures", slug)
    if key not in _state:
        _state[key] = {"slug": slug,
                       "figures": _jsonl_by(paths.figures_index_path(slug), "fig_id")}
    return _state[key]


def _book_or_error(book: str, loader):
    """(数据, 错误 JSON)：把"没这本书""书的数据读不出来"变成人话，而不是堆栈。"""
    try:
        return loader(book), None
    except _UnknownBook as e:
        return None, json.dumps({"error": str(e), "book": book,
                                 "reason": "unknown_book"}, ensure_ascii=False)
    except (OSError, ValueError) as e:
        slug = book or paths.DEFAULT_BOOK
        return None, json.dumps({
            "error": f"书目 {slug!r} 的数据读不出来：{e}",
            "book": slug, "reason": "unreadable_book",
        }, ensure_ascii=False)


def _loaded(loader):
    """按登记顺序产出其余书的数据；读不出来的书跳过，不牵连其他书。"""
    for b in _library():
        try:
            yield loader(b.slug)
        except (OSError, ValueError, _UnknownBook):
            continue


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

    返回若干条证据，每条含书、章节、书页码、原文片段，以及该片段所在小节的完整上下文。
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
        parent, _ = _clip(h.get("parent_text") or "", 3000)
        results.append({
            "rank": i,
            "book": h["book"],
            "book_title": titles.get(h["book"], h["book"]),
            "chapter": c["chapter"],
            "section": c["section"],
            "book_page": c["book_page"],
            "content_type": c.get("content_type", "mixed"),
            "text": text,
            "truncated": cut,
            "parent_excerpt": parent,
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
def read_page(book_page: int, book: str = "") -> str:
    """读取指定书页码的整页原文。

    当检索片段被截断、或需要看公式/表格的完整上下文时使用。
    书页码可在检索结果的 book_page 字段中得到。

    不应为每条证据都读取整页：片段未被截断时，search_book 返回的 parent_excerpt 已足以
    支撑回答。

    不传 book 时在全部书里找：只有一本书有这一页就直接返回它；几本书都有则返回
    candidates 要求指定 book。默认书不优先——页码在多本书之间不是唯一键。

    Args:
        book_page: 书页码（印刷页码）。
        book: 书目 slug（如结果里的 book 字段）；只有一本书有这一页时可省略。
    """
    try:
        page = int(book_page)
    except (TypeError, ValueError):
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)
    if page != book_page or page < 0:
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)

    if book:
        d, err = _book_or_error(book, _pages)
        if err:
            return err
        p = d["pages"].get(page)
        if not p:
            return json.dumps({"error": "未找到该页", "book_page": page, "book": d["slug"]},
                              ensure_ascii=False)
        return _page_json(d, p)

    hits = [(d, d["pages"][page]) for d in _loaded(_pages) if d["pages"].get(page)]
    if not hits:
        return json.dumps({"error": "未找到该页", "book_page": page,
                           "books_checked": [b.slug for b in _library()]},
                          ensure_ascii=False)
    if len(hits) > 1:
        return json.dumps({
            "error": "这一页在多本书里都有，请用 book 指定",
            "reason": "ambiguous_page",
            "book_page": page,
            "candidates": [{"book": d["slug"], "book_title": _title_of(d["slug"]),
                            "book_page": p["book_page"], "pdf_page": p["pdf_page"]}
                           for d, p in hits],
        }, ensure_ascii=False)
    return _page_json(*hits[0])


def _page_json(d: dict, p: dict) -> str:
    text, cut = _clip(p["text"], 6000)
    return json.dumps({
        "book": d["slug"],
        "book_title": _title_of(d["slug"]),
        "book_page": p["book_page"],
        "pdf_page": p["pdf_page"],
        "text": text,
        "truncated": cut,
    }, ensure_ascii=False)


@server.tool()
def get_figure(fig_id: str, book: str = "",
               inline: bool = True) -> list[TextContent | Image]:
    """按图号查询插图，并把图片本身一并返回。

    仅在需要查看图形本身时调用：题注无法呈现结构细节，取得图形后应以图形内容为准，不得
    依据题注推断。题注、书页码与尺寸已随 search_book 的检索结果给出，仅为引用时无须再次
    调用本工具。

    服务器部署时"路径"对本机毫无意义（图在服务器的 books/ 下），所以默认直接内联 PNG，
    客户端拿到的就是能看的那张图。题注、书页码、尺寸仍在同一条文本块里，供引用。

    Args:
        fig_id: 图号，如 "图6-26"；也接受带空格、长破折号（图6—26）的写法。
        book: 书目 slug；省略时在全部书里找，几本书都有这个图号则返回 candidates。
        inline: 默认 true 内联图片；客户端不能显示图片、或只想取题注时传 false。
    """
    key = _norm_fig_id(fig_id)

    def _cand(rec, book_data):
        return {"book": book_data["slug"], "book_title": _title_of(book_data["slug"]),
                "fig_id": rec["fig_id"], "caption": rec.get("caption", "")}

    if book:
        d, err = _book_or_error(book, _figures)
        if err:
            return [TextContent(type="text", text=err)]
        fig, amb = _fig_lookup(d, key)
        if amb:
            return [TextContent(type="text", text=json.dumps({
                "error": "这个图号在这本书里有多个同名插图（重复图号），请用带后缀的 fig_id 指定",
                "reason": "ambiguous_figure",
                "fig_id": fig_id,
                "candidates": [_cand(r, d) for r in amb],
            }, ensure_ascii=False))]
        if not fig:
            return [TextContent(type="text", text=json.dumps({
                "error": "未找到该图", "fig_id": fig_id, "book": d["slug"]},
                ensure_ascii=False))]
    else:
        hits = []
        for o in _loaded(_figures):
            f, cand = _fig_lookup(o, key)
            if f:
                hits.append((o, f))
            else:
                hits.extend((o, r) for r in cand)
        if not hits:
            return [TextContent(type="text", text=json.dumps({
                "error": "未找到该图", "fig_id": fig_id,
                "books_checked": [b.slug for b in _library()]}, ensure_ascii=False))]
        if len(hits) > 1:
            return [TextContent(type="text", text=json.dumps({
                "error": "这个图号在多本书里都有（或一书内重复），请用 book 指定",
                "reason": "ambiguous_figure",
                "fig_id": fig_id,
                "candidates": [_cand(r, o) for o, r in hits],
            }, ensure_ascii=False))]
        d, fig = hits[0]

    png = paths.figures_path(d["slug"]) / os.path.basename(str(fig["path"]))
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

    text = json.dumps({**fig, "book": d["slug"], "book_title": _title_of(d["slug"]),
                       "image": meta}, ensure_ascii=False)
    return [TextContent(type="text", text=text)] + ([block] if block else [])


@server.tool()
def list_formulas(query: str = "", chapter: str = "", book: str = "") -> str:
    """列出可计算的公式。用于「需算出一个数、但不确知该用哪个式子」的情形。

    三种用法：
    - 均不填写：返回章节索引（每章有几条），先观全貌
    - chapter="第8章"：列出该章全部公式及其参数名
    - query="汽蚀"：按关键词过滤

    条目自带 book（书目 slug）与 book_title；多本书都有同一章时，用 book 收窄。

    取得 id 与参数名后，以 calculate 计算。已知 formula_id 时无须调用本工具。

    Args:
        query: 关键词，匹配公式 id、名称、备注，如"汽蚀""轴径""效率""流速"。
        chapter: 章节名，如"第8章"。
        book: 书目 slug，省略则查全部书。
    """
    return json.dumps(_list_formulas(query, chapter, book), ensure_ascii=False)


@server.tool()
def calculate(formula_id: str, params: dict, book: str = "") -> str:
    """调用一个公式算出数值，返回结果、单位、书页码和原式。

    formula_id 未知时，应先调用 list_formulas 查取 id 与参数名（参数名自带单位，如 q_m3s、
    n_rpm、h_m）；本说明中已列出的 id 可直接调用，参数有误时，返回值中的 params 即为签名，
    据此重试。不得依据公式文本自行心算——书本印刷值可能存在错误，应以工具返回值为准。

    返回中的 book 是公式所属书目，book_title 是书名；cite 已含书名、章节与页码，可直接
    用于括注。同一个 formula_id 在几本书里都有时（返回里称候选），必须用 book 指定。

    判据类问题（密封能否适用、轴是否足够）无独立工具，须以 formula_id="seal_pv_check" 或
    "shaft_safety_check" 调用本工具，依其 conclusion 作答。

    返回中的 lookups 为公式内部查表所得的系数（如 motor_power 的 k、ηt），未出现在入参中，
    但结果依赖之。引用这些系数时，应采用 lookups 中的数值与页码，不得凭记忆填写。

    Args:
        formula_id: 公式 id，来自 list_formulas。
        params: 参数字典，键名必须与 list_formulas 给出的参数名完全一致。
        book: 书目 slug；仅当 formula_id 跨书重名时需要。
    """
    KB = _kb()
    books = _pump_slugs()
    if book and book not in books:
        return _unknown_book(book)
    try:
        eng, item = KB.resolve_formula(formula_id, book, books)
    except KB.Ambiguous as e:
        return json.dumps({
            "error": f"公式 {formula_id} 在多本书里都有，请用 book 指定",
            "reason": "ambiguous_formula",
            "candidates": [{"book": b, "book_title": _title_of(b)} for b in e.candidates],
        }, ensure_ascii=False)
    except KeyError as e:
        # list_formulas 返回的是 dict 摘要（不是 Formula 对象），这里只能按 dict 取
        near = [f["id"] for f in KB.list_formulas(books=books)
                if formula_id.lower() in f["id"].lower()][:8]
        return json.dumps({
            "error": str(e.args[0]) if e.args else "未知公式",
            "reason": "unknown_formula",
            "hint": "先用 list_formulas 查 id",
            "similar": near,
        }, ensure_ascii=False)
    if not isinstance(params, dict):
        return json.dumps({"error": "params 必须是对象，如 {\"q_m3s\": 0.025, \"h_m\": 30}"},
                          ensure_ascii=False)
    try:
        out = eng.calculate(formula_id, **params)
    except TypeError as e:
        return json.dumps({
            "error": f"参数不对：{e}",
            "params": _sig(item),
            "validity": item.validity,
        }, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Ambiguous":
            return json.dumps({
                "error": str(e),
                "reason": "ambiguous_table",
                "hint": "公式引用的系数表在几本书里都有，请为 calculate 指定 book",
            }, ensure_ascii=False)
        return json.dumps({"error": str(e), "formula_id": formula_id,
                           "params": _sig(item), "validity": item.validity},
                          ensure_ascii=False)
    if isinstance(out["value"], tuple):
        out["value"] = list(out["value"])
    out["book_title"] = _title_of(item.book)
    out["cite"] = f"《{_title_of(item.book)}》{item.chapter}，第{item.book_page}页"
    out["kb_version"] = version.kb_version(item.book)
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def list_tables(query: str = "", chapter: str = "", book: str = "") -> str:
    """列出可查询的系数表。用于「这个系数该取多少」的情形。

    均不填写时返回全部表的一行摘要；给出 query 或 chapter 时按条件过滤。已知 table_id 时
    无须调用本工具。条目自带 book 与 book_title；多本书都有「第8章」时用 book 收窄。

    Args:
        query: 关键词，匹配表号、名称，如"效率""余量""pv""填料"。
        chapter: 章节名，如"第8章"。
        book: 书目 slug，省略则查全部书。
    """
    return json.dumps(_list_tables(query, chapter, book), ensure_ascii=False)


@server.tool()
def lookup_table(table_id: str, key, column: str = "", book: str = "") -> str:
    """按表查值。须先调用 list_tables 取得 table_id 及其键、列含义；已知 id 与列名时可直接查询。

    本工具仅取系数，不作算术运算：数值计算应使用 calculate。

    三种表型：
    - 区间表（range）：给定值落在某档，如 P=90 kW → 表8-9 → k=1.10
    - 插值表（interp）：给定值在表内两点之间，线性插值，如 Q=45 → 表8-3 → 74.35%
    - 精确表（exact）：离散键精确匹配，如材料"45 钢"、传动方式"三角皮带传动"

    超出表格覆盖范围会直接报错，不要外推。

    返回中 book 是表所属书目，book_title 是书名，table_title 是表名（不是书名）；
    cite 已含书名、表号与页码，可直接用于括注。表号在几本书里都有时必须用 book 指定。

    Args:
        table_id: 表 id，来自 list_tables，如 "t8_9_k"。
        key: 查表键，数值或字符串（依表而定）。
        column: 列名，多列表必须给（如"电动机"）；单列表可省略。
        book: 书目 slug；仅当 table_id 跨书重名时需要。
    """
    KB = _kb()
    books = _pump_slugs()
    if book and book not in books:
        return _unknown_book(book)
    try:
        eng, tab = KB.resolve_table(table_id, book, books)
    except KB.Ambiguous as e:
        return json.dumps({
            "error": f"表号 {table_id} 在多本书里都有，请用 book 指定",
            "reason": "ambiguous_table",
            "candidates": [{"book": b, "book_title": _title_of(b)} for b in e.candidates],
        }, ensure_ascii=False)
    except KeyError as e:
        return json.dumps({"error": str(e.args[0]) if e.args else "未知表",
                           "reason": "unknown_table",
                           "hint": "先用 list_tables 查 id",
                           "similar": [r["table_id"] for r in KB.list_tables(books=books)
                                       if table_id.lower() in r["table_id"].lower()][:5]},
                          ensure_ascii=False)
    try:
        # 键的转型也在这里做：数值表收到 "abc" 只该回一条人话，
        # 不该让 ValueError 冒成 MCP 层的堆栈
        out = eng.lookup(table_id, _coerce_key(tab, key), column or None)
    except Exception as e:  # noqa: BLE001
        return json.dumps({
            "error": str(e),
            "table": f"{tab['label']} {tab['title']}",
            "key_name": tab['key']['name'], "key_unit": tab['key']['unit'],
            "columns": [c['name'] for c in tab['cols']],
            "note": tab.get('note', ''),
        }, ensure_ascii=False)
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
    """本服务没收录的书目：报出可用书目，别让调用方去猜是不是拼错了。"""
    return json.dumps({
        "error": f"本服务没有收录书目 {book!r}",
        "reason": "unknown_book",
        "books": _pump_slugs(),
    }, ensure_ascii=False)


def _brief(f: dict):
    """list_formulas 的条目：compute 给的 dict 摘要 + 书名。

    注意 compute.list_formulas 返回的是 dict（不是 Formula 对象）：服务端只能按
    字段取值，不能点属性——两边各写一套取法就是崩溃的来源。
    """
    return {
        "id": f["id"], "book": f["book"], "book_title": _title_of(f["book"]),
        "name": f["name"], "chapter": f["chapter"], "book_page": f["book_page"],
        "params": f.get("params") or [], "returns": f.get("returns", ""),
        "note": (f.get("note") or "")[:120],
    }


def _norm_ch(s: str) -> str:
    return "".join(c for c in str(s) if c.isdigit())


def _rank(f: dict, q):
    """0=id 命中，1=名称命中，2=只在备注/适用条件里出现，9=不命中。"""
    q = q.strip()
    if not q:
        return 9
    if q in f["id"]:
        return 0
    if q in f["name"]:
        return 1
    if q in (f.get("note") or "") or q in (f.get("validity") or ""):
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


def _list_formulas(query: str, chapter: str, book: str = ""):
    KB = _kb()
    books = _pump_slugs()
    if book and book not in books:
        return json.loads(_unknown_book(book))
    # 参数签名由 compute 附带（with_params）：服务端不再自己翻 Formula 对象
    items = KB.list_formulas(book, books, with_params=True)

    if chapter:
        want = _norm_ch(chapter)
        items = [f for f in items if _norm_ch(f["chapter"]) == want]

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
        # 中文子串不通用的兜底：如"轴径" 匹配不到 "轴最小直径"，退化为逐字包含
        if len(scored) < 3 and len(query.strip()) >= 2:
            chars = [c for c in query.strip() if not c.isspace()]
            seen = {id(f) for f, _ in scored}
            for f in items:
                if id(f) in seen:
                    continue
                if all(c in f["name"] for c in chars):
                    scored.append((f, 1))          # 名称逐字命中，优先于备注命中
                elif all(c in (f["id"] + f["name"] + (f.get("note") or "")) for c in chars):
                    scored.append((f, 6))
        scored.sort(key=lambda t: (t[1], t[0]["id"]))
        items = [f for f, _ in scored]

    if not chapter and not query:
        # 只给章节索引，不一次吐 90 条；按书分组，两本书的第8章不混成一行
        groups = {}
        for f in items:
            g = groups.setdefault((f["book"], f["chapter"]), {"count": 0, "examples": []})
            g["count"] += 1
            if len(g["examples"]) < 4:
                g["examples"].append(f'{f["id"]}({f["name"]})')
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
            "next": "用 chapter='第8章' 或 query='效率' 缩小范围，再调 calculate",
        }

    if not items:
        return {"count": 0, "hint": "没有匹配的公式，换个关键词，或不带参数看章节索引"}

    out = {"mode": "清单", "count": len(items), "formulas": [_brief(f) for f in items]}
    if hint:
        out["hint"] = hint
    return out


def _list_tables(query: str, chapter: str, book: str = ""):
    KB = _kb()
    books = _pump_slugs()
    if book and book not in books:
        return json.loads(_unknown_book(book))
    items = KB.list_tables(book, books)
    if chapter:
        items = [r for r in items if _table_chapter(r) == _norm_ch(chapter)]
    if query:
        items = [r for r in items
                 if query in r["table_id"] or query in r["title"] or query in r["label"]]
    if not items:
        return {"count": 0, "hint": "没有匹配的表，换个关键词（如'效率''余量''pv''填料''管路'）"}
    for r in items:
        r["book_title"] = _title_of(r["book"])
    return {"count": len(items), "tables": items}


_TID_CH = re.compile(r"^t(\d+)_")


def _table_chapter(row):
    """表所属章：只认 table_id 的 ``t{章}_`` 前缀，不按页码推。

    这里曾有一段"page→章"的兜底表，那是把《现代泵》的页码布局写进了通用服务：
    第二本书表号不是 ``t<章>_`` 时会被安上一个本书的章号，``list_tables
    chapter=...`` 于是静默给出错数据。查不到章就返回空串，让筛选自然排除。
    """
    m = _TID_CH.match(str(row.get("table_id", "")))
    return m.group(1) if m else ''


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
