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

from mcp.server.mcpserver import MCPServer  # noqa: E402

from server.common import catalog, paths  # noqa: E402

INSTRUCTIONS = """本服务提供《现代泵理论与设计》（关醒凡编著，中国宇航出版社 2011 年，859 页）的知识检索与计算。

使用规则：
1. 用户提出泵相关问题时，必须先调用 search_book 检索，不得凭记忆作答。
   只关心机械（材料/强度/密封）或化工（介质/腐蚀）内容时，传 scope（如 "mechanical"）
   缩小学科范围；不传则查本服务适用的全部书目，结果里的 book 字段标明来自哪本。
2. 检索结果不足或片段不完整时，可换关键词重试，或用 read_page 读取该页完整原文。
3. 回答必须标注出处，格式：[第X章 X.X，第P页]；涉及插图时注明"图X-Y"。
4. 数值、公式、系数只能来自检索结果、read_page 原文、calculate 或 lookup_table 的返回值，
   禁止自行心算、推算或补全。
5. 凡需要算出具体数值的问题，必须走 list_formulas → calculate，或 list_tables → lookup_table，
   不要照着检索到的公式文本自己算。书本印刷值本身可能印错（如 p692 的 pv 印成 4.68，实为 4.61），
   工具返回值才是准的。任何中间值（包括"如果换个参数会怎样"）也必须走工具，不许心算。
6. calculate 返回里的 lookups 是公式内部查表得到的系数（如 k、ηt），引用时用它的值和页码。
   lookup_table 返回里若带 warning 字段，必须原样转述（说明"书上印 X，本库按 Y"）。
7. 遇到电机极数、传动方式、材料、口径这类离散选型，先 list_tables 看有没有对应的表
   （如电机极数→同步转速 是表8-2）。没有查表就不要写具体档位。

   例外：下列系数已由公式自动查表，**不要再手动 lookup**，直接调公式即可——
   pump_efficiency（表8-3~8-8 + 表8-6 效率与修正）、motor_power（表8-9 k、表8-10 ηt）、
   motor_rated_speed（表8-2 极数→同步转速）、axial_pitch 给 ns_cn（表16-3 叶片数）。
   它们返回的 lookups 里带页码，引用时用那里的值。

   判据类问题（"这个密封能不能用""这根轴够不够"）直接调 seal_pv_check / shaft_safety_check，
   它们已经把许用值查出来并比完了，返回 verdict（合格/超限/不合格）和 conclusion（一句话结论），
   照 conclusion 说，不要自己再比一次。
8. 引用格式里不许出现"X.X"这类占位章节号；查不到准确小节就只写章节和页码。
9. 检索结果与问题无关时，明确回答"本书未涉及该内容"，不要用通用知识替代。
10. 多轮追问时，每次都要用本轮问题重新检索，不要沿用上一轮的证据。

计算类问题的典型路径：
  问"90 m³/h、50 m 该配多大电机" → list_formulas(query="功率") → calculate("shaft_power", ...)
  → list_tables(query="余量") → lookup_table("t8_9_k", 轴功率)
  问"DN100 管 0.025 m³/s 流速多少" → list_formulas(query="流速") → calculate("pipeline_velocity", ...)

学科范围：泵的基本理论、相似理论、汽蚀、选型与应用、试验、水力设计、轴向力平衡、
强度与临界转速、轴封、材料、典型结构。
"""

VERSION = "1.7.0"

server = MCPServer(name="pump-kb", instructions=INSTRUCTIONS, version=VERSION)

_state = {}


def _searcher(scope: str = ""):
    """按学科 scope 组装检索器；同一 scope 在进程内只建一次。

    scope 为空 → 所有 applies_to 含 pump 的书（泵书 + 将来的材料/腐蚀手册）。
    scope="mechanical" → 再加学科过滤，只查讲机械的那几本。
    """
    if ("search", scope) not in _state:
        from server.common.search import Searcher  # noqa: PLC0415

        domains = _terms(scope)
        books = catalog.select(domains=domains, applies_to="pump")
        if not books:
            return None, domains
        _state[("search", scope)] = Searcher([b.slug for b in books])
    return _state[("search", scope)], _terms(scope)


def _book_data(book: str = ""):
    """按书加载整页与插图索引；page/fig 的编号只在单本内有意义。"""
    slug = book or paths.DEFAULT_BOOK
    key = ("kb", slug)
    if key not in _state:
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


@server.tool()
def search_book(query: str, top_k: int = 5, scope: str = "") -> str:
    """检索《现代泵理论与设计》原文。

    返回若干条证据，每条含书、章节、书页码、原文片段，以及该片段所在小节的完整上下文。
    用于回答泵专业问题：理论、计算、选型、结构、故障、材料等。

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

    results = []
    for i, h in enumerate(hits, 1):
        c = h["chunk"]
        results.append({
            "rank": i,
            "book": h["book"],
            "chapter": c["chapter"],
            "section": c["section"],
            "book_page": c["book_page"],
            "content_type": c.get("content_type", "mixed"),
            "text": c["text"][:900],
            "parent_excerpt": (h.get("parent_text") or "")[:1200],
        })
    return json.dumps({"query": query, "scope": domains or "all",
                       "books": s.slugs, "count": len(results), "results": results},
                      ensure_ascii=False)


@server.tool()
def read_page(book_page: int, book: str = "") -> str:
    """读取指定书页码的整页原文。

    当检索片段被截断、或需要看公式/表格的完整上下文时使用。
    书页码可在检索结果的 book_page 字段中得到。

    Args:
        book_page: 书页码（印刷页码），1-847。
        book: 书目 slug（如结果里的 book 字段）；只有一本书时可省略。
    """
    d = _book_data(book)
    p = d["pages"].get(int(book_page))
    if not p:
        return json.dumps({"error": "未找到该页", "book_page": book_page,
                           "book": d["slug"]}, ensure_ascii=False)
    return json.dumps({
        "book": d["slug"],
        "book_page": p["book_page"],
        "pdf_page": p["pdf_page"],
        "text": p["text"][:6000],
        "truncated": len(p["text"]) > 6000,
    }, ensure_ascii=False)


@server.tool()
def get_figure(fig_id: str, book: str = "") -> str:
    """按图号查询插图信息。

    Args:
        fig_id: 图号，如 "图6-26"；也接受带空格的写法。
        book: 书目 slug；只有一本书时可省略。
    """
    d = _book_data(book)
    key = str(fig_id).replace(" ", "").replace("—", "-").replace("–", "-")
    fig = d["figures"].get(key)
    if not fig:
        # 模糊匹配
        cand = [v for k, v in d["figures"].items() if key and key in k]
        fig = cand[0] if cand else None
    if not fig:
        return json.dumps({"error": "未找到该图", "fig_id": fig_id,
                           "book": d["slug"]}, ensure_ascii=False)
    return json.dumps({**fig, "book": d["slug"]}, ensure_ascii=False)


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
    out["cite"] = f"{item.chapter} {item.book_page} 页"
    return json.dumps(out, ensure_ascii=False)


@server.tool()
def list_tables(query: str = "", chapter: str = "") -> str:
    """列出可查询的系数表（54 张）。用于"这个系数该取多少"的情况。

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
    k = _coerce_key(tab, key)
    try:
        out = t.lookup(table_id, k, column or None)
    except Exception as e:  # noqa: BLE001
        return json.dumps({
            "error": str(e),
            "table": f"{tab['label']} {tab['title']}",
            "key_name": tab['key']['name'], "key_unit": tab['key']['unit'],
            "columns": [c['name'] for c in tab['cols']],
            "note": tab.get('note', ''),
        }, ensure_ascii=False)
    out["cite"] = f"{tab['label']}，第{tab['book_page']}页"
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
    return [t for t in re.split(r"[\s,，、/;；]+", query.strip()) if t]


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


_CH_MAP = {4: '4', 6: '6', 8: '8', 9: '9', 11: '11', 15: '15', 16: '16', 19: '19', 20: '20', 21: '21', 22: '22'}


def _table_chapter(row):
    p = row["book_page"]
    for lo, hi, ch in ((0, 79, '4'), (80, 189, '6'), (190, 302, '8'), (303, 362, '9'),
                       (363, 423, '11'), (424, 490, '15'), (491, 529, '16'),
                       (530, 599, '19'), (600, 623, '20'), (624, 677, '21'), (678, 900, '22')):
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

            return await JSONResponse({"status": "ok", "server": "pump-kb",
                                       "version": VERSION})(scope, receive, send)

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

    host = _arg("--host", "0.0.0.0")
    port = int(_arg("--port", "8848"))
    token = _arg("--token", os.environ.get("PUMP_KB_TOKEN", "")) or ""

    # 无状态 + JSON 响应：每个请求独立，便于多副本与反代，也不依赖 SSE 长连接
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        host=host,
    )
    app = _Guard(app, token)

    if not token and host not in ("127.0.0.1", "localhost", "::1"):
        print("[pump-kb] 警告：未设置 PUMP_KB_TOKEN 却对外监听，任何人都能调用。"
              "生产环境请设 token，或只绑 127.0.0.1 交给反代。", file=sys.stderr)
    print(f"[pump-kb] {VERSION}  http://{host}:{port}/mcp  "
          f"auth={'bearer' if token else 'none'}  health=/healthz", file=sys.stderr)
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
