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

一、检索
1. 用户提出泵相关问题时，必须先调用 search_book，不得凭记忆作答。只关心机械（材料、强度、
   密封）或化工（介质、腐蚀）内容时，传 scope 收窄学科范围。
2. 检索结果不足或片段被截断时，换关键词重试，或用 read_page 读取该页原文。多本书时
   read_page / get_figure 会自动找唯一含该项的书；同一页码或图号在书中重复出现时返回
   candidates，此时必须用 book 指定，不得猜测。get_figure 会连图片一并返回，看图说话，
   不要凭题注猜内容。
3. 检索结果与问题无关时，直接回答"知识库未涉及该内容"，不得用通用知识替代。
4. 多轮追问时，用本轮问题重新检索，不得沿用上一轮的证据。

二、计算
5. 凡需要算出具体数值，必须走 list_formulas → calculate，或 list_tables → lookup_table，
   禁止照着检索到的公式文本自行心算、推算或补全。中间值（包括"换个参数会怎样"）同样走工具。
6. 离散选型（电机极数、传动方式、材料、口径）先 list_tables 查表，如极数到同步转速见
   表8-2；没有对应表就不要写具体档位。
   例外：pump_efficiency、motor_power、motor_rated_speed、axial_pitch 已内置查表，直接调
   公式即可，不要手动 lookup；它们返回的 lookups 带页码，引用时用那里的值。
7. lookups 是公式内部查表得到的系数（如 k、ηt），引用时用它的值和页码。lookup_table
   返回带 warning 时必须原样转述，注明「书上印 X，本库按 Y」。
8. 判据类问题（密封能不能用、轴够不够）直接调 seal_pv_check / shaft_safety_check，按其
   返回的 conclusion 作答，不要自行比较。

三、出处标注
9. 行内用短码，紧跟被指内容的句末、句号之前，短码取自工具返回的 short 字段：
   正例：管内流速为 $3.183\ \mathrm{m/s}$，处于经济流速区间[p149]。
   正例：泵轴最小直径按扭矩确定[表8-11]。
   反例：管内流速为 3.183 m/s（第149页）
   反例：管内流速为 3.183 m/s [《现代泵理论与设计》第149页]
   短码只有三种形态：[p页码]、[表号]、[图号]；同一出处只登记一次，重复引用沿用同一短码。
   式号（如式8-2）不是短码：正文写出式号时，该式内容必须已经写出，并在同句给出该式
   所在页的 [p页码]，文末一并登记；式号只能取自 read_page / search_book 返回的原文，
   不得凭记忆编号。只记得式子、不确定编号时，直接写式子，不写式号。
10. 每个短码在文末「出处」清单展开一次，一条一行，书名不得省略，即使只收录一本书：
    ## 出处
    - [p249] 《现代泵理论与设计》第8章 8.2.1 · 叶轮主要几何参数介绍
    - [表8-11] 《现代泵理论与设计》表8-11 · 泵轴常用材料的许用切应力，第249页
    没有短码时不出这一节。页码已在短码里，句中不要再写「第149页」。
11. 引用原文用摘录块：独占段落，块内只放原文，末行署名；超过三行或 200 字用「……」截断，
    解读另起一段，不得写进块内：
    > 泵轴的直径应按其承受的外载荷（拉、压、弯、扭）和刚度及临界转速条件确定。
    >
    > —— 《现代泵理论与设计》第8章 8.2.2，第249页
    摘录块自带署名，不再登记短码，也不进「出处」清单。

四、表达
12. 公式一律用 LaTeX，只有两种合法写法：
    · 行内：$...$，同一行内成对闭合，一行只写一个公式
      例：$n_s=\frac{3.65n\sqrt{Q}}{H^{0.75}}=53.84$
    · 独立公式：起始的 $$ 与收尾的 $$ 必须各自独占一行，内容写在两者之间：
      $$
      P=\frac{\rho gQH}{1000\eta}=35.93\ \mathrm{kW}
      $$
    · 严禁把收尾的 $$ 写在行末（如 =53.84$$）：它不是收尾，整段会被当成公式一直吞到
      文末，表格与标题全部变成代码块。也禁止用 ``` 代码块包裹公式。
    · calculate 返回的 latex 字段原样嵌入；变量首次出现时用 $...$ 标示
13. 回答格式按问题性质自行选择，不套固定模板，也不规定小节顺序。可参考：
    查数值、做计算：先给结论（含数值与短码），再给代入过程与结果
    概念、原理、结构：以摘录或分点说明为主，必要时补一句结论
    选型、多方案对比：表格对照，表后给一句取舍建议
    单点事实、简单确认：一两句话直接答，不凑小节
    内容少时直接成段；内容多到需要分节时才加二级标题，节名按实际内容拟定，
    不写空节，不为了套格式而写。唯一固定的是规则 10 的「出处」清单，置于最末。
14. 多档位、多参数对照用 Markdown 表格：表头、分隔行、数据行各自成行，表格前后各留空行，
    不得与段落写在同一行。单位写在表头或单元格内。
15. 数值用工具返回值，保留与原书一致的有效数字，不得四舍五入到更低精度；单位不自行换算。
16. 出处中的章节号、表号、图号、式号必须取自工具返回值或原文，不得出现「第X章」这类
    占位符；查不到准确小节时只写章节与页码。式号与其所在页对不上时，删式号、留页码。

五、典型路径
  问"90 m³/h、50 m 该配多大电机"
    → list_formulas(query="功率") → calculate("shaft_power", …)
    → list_tables(query="余量") → lookup_table("t8_9_k", 轴功率)
  问"DN100 管 0.025 m³/s 流速多少"
    → list_formulas(query="流速") → calculate("pipeline_velocity", …)

学科范围：泵的基本理论、相似理论、汽蚀、选型与应用、试验、水力设计、轴向力平衡、
强度与临界转速、轴封、材料、典型结构。
"""


def _library() -> list:
    """本服务当前能用的书。书目由 books/*/book.yaml 决定，不在文案里写死。

    读坏了不该让服务起不来：返回空列表，由 preflight 报出真正的原因。
    """
    try:
        return catalog.select(applies_to="pump")
    except Exception:  # noqa: BLE001
        return []


def _library_summary() -> list[dict]:
    return [{"slug": b.slug, "title": b.title, "domains": list(b.domains)} for b in _library()]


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
    lines.append("书目由服务器端决定，检索结果里的 book 字段标出来自哪本；"
                 "新增书不需要换客户端，也不影响已有引用格式。")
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
    """
    if len(text) <= limit:
        return text, False
    cut = text.rfind("\n", 0, limit)
    if cut < limit // 2:
        cut = limit
    prefix = text[:cut]
    if prefix.count("$$") % 2:
        j = prefix.rfind("$$")
        if j > 0:
            cut = j
            prefix = text[:cut]
    if prefix.count("<table") > prefix.count("</table>"):
        j = prefix.rfind("<table")
        if j > 0:
            cut = j
    img = prefix.rfind("![](")
    if img != -1 and ")" not in prefix[img:]:
        cut = img
    return text[:cut].rstrip(), True

server = MCPServer(name="pump-kb", instructions=INSTRUCTIONS, version=VERSION)

_state = {}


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


def _book_data(book: str = ""):
    """按书加载整页与插图索引；page/fig 的编号只在单本内有意义。

    slug 来自调用方，且会被拼进文件路径，所以必须先在书目登记里核实——
    否则 ``book="../../deploy"`` 这种输入等于让外部决定读哪个文件。
    """
    slug = book or paths.DEFAULT_BOOK
    key = ("kb", slug)
    if key not in _state:
        try:
            catalog.get(slug)                    # 只认 books/<slug>/book.yaml 登记过的
        except KeyError as e:
            raise _UnknownBook(e.args[0]) from None

        pages = {}
        with open(paths.pages_path(slug), encoding="utf-8") as f:
            for line in f:
                p = json.loads(line)
                pages[p["book_page"]] = p

        figs = {}
        with open(paths.figures_index_path(slug), encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                figs[r["fig_id"]] = r
        _state[key] = {"slug": slug, "pages": pages, "figures": figs}
    return _state[key]


def _book_or_error(book: str):
    """(数据, 错误 JSON)：把"没这本书"变成一条人话，而不是 FileNotFoundError 堆栈。"""
    try:
        return _book_data(book), None
    except _UnknownBook as e:
        return None, json.dumps({"error": str(e), "book": book}, ensure_ascii=False)


def _loaded_books(exclude: str = ""):
    """按登记顺序产出其余书的数据；读不出来的书跳过，不牵连其他书。"""
    for b in _library():
        if b.slug == exclude:
            continue
        try:
            yield _book_data(b.slug)
        except (OSError, ValueError, _UnknownBook):
            continue


def _title_of(slug: str) -> str:
    for b in _library():
        if b.slug == slug:
            return b.title
    return slug


def _cite_book() -> str:
    """cite 字段的书名前缀。

    公式与系数表是跨书复用的资产，本身不记书名；只收录一本书时由服务端补上，
    多书时留空——那种情况下无法判定某个公式出自哪本，宁可空着也不猜。
    """
    books = _library()
    return f"《{books[0].title}》" if len(books) == 1 else ""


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

    Args:
        query: 检索词或问题，中文，尽量包含专业术语（如"汽蚀余量 计算"）。
        top_k: 返回条数，1-8，默认 5。
        scope: 限定学科，逗号分隔，如 "mechanical"；留空则查本服务适用的全部书目。
    """
    s, domains = _searcher(scope)
    if s is None:
        return json.dumps({
            "error": f"没有书匹配 scope={scope!r}",
            "hint": "去掉 scope 重试，或检查 book.yaml 的 domains / applies_to",
        }, ensure_ascii=False)
    k = max(1, min(int(top_k or 5), 8))
    hits = s.search(query, k)
    titles = {b.slug: b.title for b in _library()}

    results = []
    for i, h in enumerate(hits, 1):
        c = h["chunk"]
        text, cut = _clip(c["text"], 900)
        parent, _ = _clip(h.get("parent_text") or "", 3000)
        results.append({
            "rank": i,
            "book": h["book"],
            "title": titles.get(h["book"], h["book"]),
            "chapter": c["chapter"],
            "section": c["section"],
            "book_page": c["book_page"],
            "short": f"p{c['book_page']}",
            "content_type": c.get("content_type", "mixed"),
            "text": text,
            "truncated": cut,
            "parent_excerpt": parent,
        })
    return json.dumps({"query": query, "scope": domains or "all",
                       "books": s.slugs, "mode": s.mode,
                       "model_note": s.model_note,
                       "count": len(results), "results": results},
                      ensure_ascii=False)


@server.tool()
def read_page(book_page: int, book: str = "") -> str:
    """读取指定书页码的整页原文。

    当检索片段被截断、或需要看公式/表格的完整上下文时使用。
    书页码可在检索结果的 book_page 字段中得到。

    不传 book 时：先查默认书；默认书没有这一页，再找唯一含该页的其它书。
    同一页码在多本书里都有时不会替你选，返回 candidates 要求指定 book。

    Args:
        book_page: 书页码（印刷页码）。
        book: 书目 slug（如结果里的 book 字段）；只有一本书时可省略。
    """
    d, err = _book_or_error(book)
    if err:
        return err

    try:
        page = int(book_page)
    except (TypeError, ValueError):
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)
    if page != book_page or page < 0:
        return json.dumps({"error": "book_page 必须是整数（印刷页码）",
                           "book_page": book_page}, ensure_ascii=False)
    p = d["pages"].get(page)
    if not p and not book:
        others = [o for o in _loaded_books(exclude=d["slug"]) if o["pages"].get(page)]
        if len(others) == 1:
            d, p = others[0], others[0]["pages"][page]
        elif len(others) > 1:
            return json.dumps({
                "error": "这一页在多本书里都有，请用 book 指定",
                "book_page": page,
                "candidates": [{"book": o["slug"], "title": _title_of(o["slug"])}
                               for o in others],
            }, ensure_ascii=False)

    if not p:
        out = {"error": "未找到该页", "book_page": page, "book": d["slug"]}
        if not book:
            out["books_checked"] = [b.slug for b in _library()]
        return json.dumps(out, ensure_ascii=False)
    text, cut = _clip(p["text"], 6000)
    return json.dumps({
        "book": d["slug"],
        "title": _title_of(d["slug"]),
        "book_page": p["book_page"],
        "short": f"p{p['book_page']}",
        "pdf_page": p["pdf_page"],
        "text": text,
        "truncated": cut,
    }, ensure_ascii=False)


@server.tool()
def get_figure(fig_id: str, book: str = "",
               inline: bool = True) -> list[TextContent | Image]:
    """按图号查询插图，并把图片本身一并返回。

    服务器部署时"路径"对本机毫无意义（图在服务器的 books/ 下），所以默认直接内联 PNG，
    客户端拿到的就是能看的那张图。题注、书页码、尺寸仍在同一条文本块里，供引用。

    Args:
        fig_id: 图号，如 "图6-26"；也接受带空格、长破折号（图6—26）的写法。
        book: 书目 slug；省略时先查默认书，没有这个图号再找唯一含它的书。
        inline: 默认 true 内联图片；客户端不能显示图片、或只想取题注时传 false。
    """
    d, err = _book_or_error(book)
    if err:
        return [TextContent(type="text", text=err)]
    key = _norm_fig_id(fig_id)
    fig, amb = _fig_lookup(d, key)

    def _cand(rec, book_data):
        return {"book": book_data["slug"], "title": _title_of(book_data["slug"]),
                "fig_id": rec["fig_id"], "caption": rec.get("caption", "")}

    if amb:
        return [TextContent(type="text", text=json.dumps({
            "error": "这个图号在本库里有多个同名插图（重复图号），请用 book 或带后缀的 fig_id 指定",
            "fig_id": fig_id,
            "candidates": [_cand(r, d) for r in amb],
        }, ensure_ascii=False))]

    if not fig and not book:
        found, ambiguous = [], []
        for o in _loaded_books(exclude=d["slug"]):
            f, cand = _fig_lookup(o, key)
            if f:
                found.append((o, f))
            else:
                ambiguous.extend((o, r) for r in cand)
        hits = found + ambiguous
        if len(hits) == 1:
            d, fig = hits[0]
        elif len(hits) > 1:
            return [TextContent(type="text", text=json.dumps({
                "error": "这个图号在多本书里都有，请用 book 指定",
                "fig_id": fig_id,
                "candidates": [_cand(r, o) for o, r in hits],
            }, ensure_ascii=False))]
    if not fig:
        out = {"error": "未找到该图", "fig_id": fig_id, "book": d["slug"]}
        if not book:
            out["books_checked"] = [b.slug for b in _library()]
        return [TextContent(type="text", text=json.dumps(out, ensure_ascii=False))]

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

    text = json.dumps({**fig, "book": d["slug"], "title": _title_of(d["slug"]),
                       "short": fig["fig_id"], "image": meta}, ensure_ascii=False)
    return [TextContent(type="text", text=text)] + ([block] if block else [])


@server.tool()
def list_formulas(query: str = "", chapter: str = "") -> str:
    """列出可计算的公式。用于"要算一个数但不知道该用哪个式子"的情况。

    三种用法：
    - 都不填：返回章节索引（每章有几条），先看全貌
    - chapter="第8章"：列出该章全部公式及其参数名
    - query="汽蚀"：按关键词过滤

    拿到 id 和参数名后，用 calculate 计算。

    Args:
        query: 关键词，匹配公式 id、名称、备注，如"汽蚀""轴径""效率""流速"。
        chapter: 章节名，如"第8章"。
    """
    return json.dumps(_list_formulas(query, chapter), ensure_ascii=False)


@server.tool()
def calculate(formula_id: str, params: dict) -> str:
    """调用一个公式算出数值，返回结果、单位、书页码和原式。

    必须先用 list_formulas 查到 formula_id 和它的参数名（参数名自带单位，如 q_m3s、n_rpm、h_m）。
    不要自己照着公式文本心算——书本印刷值可能印错，工具返回值才是准的。

    返回里的 lookups 是公式内部自己查表得到的系数（如 motor_power 的 k、ηt），
    它们没有出现在入参里但结果依赖它们。引用这些系数时用 lookups 里的值和页码，
    不要凭记忆写。

    Args:
        formula_id: 公式 id，来自 list_formulas。
        params: 参数字典，键名必须与 list_formulas 给出的参数名完全一致。
    """
    f = _formulas()
    item = f.REGISTRY.get(formula_id)
    if item is None:
        near = [k for k in f.REGISTRY if formula_id.lower() in k.lower()][:8]
        return json.dumps({
            "error": f"未知公式 {formula_id}",
            "hint": "先用 list_formulas 查 id",
            "similar": near,
        }, ensure_ascii=False)
    if not isinstance(params, dict):
        return json.dumps({"error": "params 必须是对象，如 {\"q_m3s\": 0.025, \"h_m\": 30}"},
                          ensure_ascii=False)
    try:
        out = f.calculate(formula_id, **params)
    except TypeError as e:
        return json.dumps({
            "error": f"参数不对：{e}",
            "params": _sig(item),
            "validity": item.validity,
        }, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": str(e), "formula_id": formula_id,
                           "params": _sig(item), "validity": item.validity},
                          ensure_ascii=False)
    if isinstance(out["value"], tuple):
        out["value"] = list(out["value"])
    out["cite"] = f"{_cite_book()}{item.chapter}，第{item.book_page}页"
    out["short"] = f"p{item.book_page}"
    out["kb_version"] = version.kb_version()
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def list_tables(query: str = "", chapter: str = "") -> str:
    """列出可查询的系数表。用于"这个系数该取多少"的情况。

    都不填则返回全部表的一行摘要；给 query 或 chapter 则过滤。

    Args:
        query: 关键词，匹配表号、名称，如"效率""余量""pv""填料"。
        chapter: 章节名，如"第8章"。
    """
    return json.dumps(_list_tables(query, chapter), ensure_ascii=False)


@server.tool()
def lookup_table(table_id: str, key, column: str = "") -> str:
    """按表查值。必须先用 list_tables 拿到 table_id 和它的键/列含义。

    三种表型：
    - 区间表（range）：给定值落在某档，如 P=90 kW → 表8-9 → k=1.10
    - 插值表（interp）：给定值在表内两点之间，线性插值，如 Q=45 → 表8-3 → 74.35%
    - 精确表（exact）：离散键精确匹配，如材料"45 钢"、传动方式"三角皮带传动"

    超出表格覆盖范围会直接报错，不要外推。

    Args:
        table_id: 表 id，来自 list_tables，如 "t8_9_k"。
        key: 查表键，数值或字符串（依表而定）。
        column: 列名，多列表必须给（如"电动机"）；单列表可省略。
    """
    t = _tables()
    if table_id not in t.TABLES:
        return json.dumps({"error": f"未知表 {table_id}",
                           "hint": "先用 list_tables 查 id",
                           "similar": [k for k in t.TABLES if table_id.lower() in k.lower()][:5]},
                          ensure_ascii=False)
    tab = t.TABLES[table_id]
    try:
        # 键的转型也在这里做：数值表收到 "abc" 只该回一条人话，
        # 不该让 ValueError 冒成 MCP 层的堆栈
        out = t.lookup(table_id, _coerce_key(tab, key), column or None)
    except Exception as e:  # noqa: BLE001
        return json.dumps({
            "error": str(e),
            "table": f"{tab['label']} {tab['title']}",
            "key_name": tab['key']['name'], "key_unit": tab['key']['unit'],
            "columns": [c['name'] for c in tab['cols']],
            "note": tab.get('note', ''),
        }, ensure_ascii=False)
    out["cite"] = f"{_cite_book()}{tab['label']}，第{tab['book_page']}页"
    out["short"] = str(tab["label"]).replace(" ", "")
    out["kb_version"] = version.kb_version()
    return json.dumps(out, ensure_ascii=False)


def _formulas():
    if "formulas" not in _state:
        from compute import formulas as F  # noqa: PLC0415

        _state["formulas"] = F
    return _state["formulas"]


def _tables():
    if "tables" not in _state:
        from compute import tables as T  # noqa: PLC0415

        _state["tables"] = T
    return _state["tables"]


def _sig(f):
    """参数签名，带单位：q_m3s, h_m, n_rpm=2950"""
    out = []
    for name, p in inspect.signature(f.fn).parameters.items():
        out.append(name if p.default is inspect.Parameter.empty else f"{name}={p.default:g}"
                   if isinstance(p.default, (int, float)) else f"{name}={p.default}")
    return out


def _brief(f):
    return {
        "id": f.id, "name": f.name, "chapter": f.chapter, "book_page": f.book_page,
        "params": _sig(f), "returns": f.ret_unit, "note": (f.note or "")[:120],
    }


def _norm_ch(s: str) -> str:
    return "".join(c for c in str(s) if c.isdigit())


def _hit(f, q):
    q = q.strip()
    return q in f.id or q in f.name or q in (f.note or "") or q in (f.validity or "")


def _rank(f, q):
    """0=id 命中，1=名称命中，2=只在备注/适用条件里出现，9=不命中。"""
    q = q.strip()
    if not q:
        return 9
    if q in f.id:
        return 0
    if q in f.name:
        return 1
    if q in (f.note or "") or q in (f.validity or ""):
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


def _list_formulas(query: str, chapter: str):
    F = _formulas()
    items = list(F.REGISTRY.values())

    if chapter:
        want = _norm_ch(chapter)
        items = [f for f in items if _norm_ch(f.chapter) == want]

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
                if all(c in f.name for c in chars):
                    scored.append((f, 1))          # 名称逐字命中，优先于备注命中
                elif all(c in (f.id + f.name + (f.note or "")) for c in chars):
                    scored.append((f, 6))
        scored.sort(key=lambda t: (t[1], t[0].id))
        items = [f for f, _ in scored]

    if not chapter and not query:
        # 只给章节索引，不一次吐 90 条
        groups = {}
        for f in items:
            g = groups.setdefault(f.chapter, {"count": 0, "examples": []})
            g["count"] += 1
            if len(g["examples"]) < 4:
                g["examples"].append(f"{f.id}({f.name})")
        return {
            "mode": "章节索引",
            "total": len(items),
            "chapters": [
                {"chapter": ch, "count": g["count"], "e.g.": "、".join(g["examples"])}
                for ch, g in sorted(groups.items(),
                                    key=lambda kv: int(''.join(c for c in kv[0] if c.isdigit()) or 0))
            ],
            "next": "用 chapter='第8章' 或 query='效率' 缩小范围，再调 calculate",
        }

    if not items:
        return {"count": 0, "hint": "没有匹配的公式，换个关键词，或不带参数看章节索引"}

    out = {"mode": "清单", "count": len(items), "formulas": [_brief(f) for f in items]}
    if hint:
        out["hint"] = hint
    return out


def _list_tables(query: str, chapter: str):
    T = _tables()
    rows = T.list_tables()
    items = rows
    if chapter:
        items = [r for r in items if _table_chapter(r) == _norm_ch(chapter)]
    if query:
        items = [r for r in items
                 if query in r["table_id"] or query in r["title"] or query in r["label"]]
    if not items:
        return {"count": 0, "hint": "没有匹配的表，换个关键词（如'效率''余量''pv''填料''管路'）"}
    return {"count": len(items), "tables": items}


_CH_MAP_PAGES = ((0, 79, '4'), (80, 189, '6'), (190, 302, '8'), (303, 362, '9'),
                 (363, 423, '11'), (424, 490, '15'), (491, 529, '16'),
                 (530, 599, '19'), (600, 623, '20'), (624, 677, '21'), (678, 900, '22'))

_TID_CH = re.compile(r"^t(\d+)_")


def _table_chapter(row):
    """表所属章：优先用 table_id 的 ``t{章}_`` 前缀（与书无关），页段只作兜底。"""
    m = _TID_CH.match(str(row.get("table_id", "")))
    if m:
        return m.group(1)
    p = row["book_page"]
    for lo, hi, ch in _CH_MAP_PAGES:
        if lo <= p <= hi:
            return ch
    return ''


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
