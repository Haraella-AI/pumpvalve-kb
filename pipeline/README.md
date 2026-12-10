# pipeline/ —— 离线建库

在 GPU 工作站跑，产出写回 `books/` 与 `data/`。服务器不装这里的任何依赖。

## 阶段的顺序与依赖

```
source/*.pdf
   │  parse   MinerU 全书 OCR（GPU，几小时，断点续跑）
   ▼
data/work/<slug>/mineru/full.json          ← 中间产物，不进 git
   ├─ pages     → books/<slug>/pages/pages.jsonl          （859 页）
   ├─ struct    → books/<slug>/chunks/chunks.jsonl        （1,851 块）
   │              books/<slug>/sections/sections.jsonl    （509 节）
   │  chapters  → books/<slug>/sections/chapters.txt
   ├─ figures   → books/<slug>/figures/*.png              （1,249 张）
   └─ tables    → books/<slug>/tables/tables_raw.json     （446 张原始表）
                     │  curate（人工核过的 parts + 勘误）
                     ▼
                  compute/<slug>/tables.json（54 张）
chunks ── index ──→ data/index/<slug>/{bm25.pkl, embeddings.npy, index_meta.json}
```

`pages` / `struct` / `figures` 都从 `full.json` 出发，互不依赖；`index` 依赖 `struct`；
`curate` 依赖 `tables` 的产出只作对照，真正录入的是 `parts/`。

## 命令

```powershell
python -m pipeline.run --list                     # 看有哪些 stage
python -m pipeline.run                            # 默认：pages → struct → chapters → index
python -m pipeline.run --stages tables,curate     # 只重跑表格
python -m pipeline.run --stages index --bm25-only # 只重建词法索引（秒级）
python -m pipeline.run --stages parse             # 全量 OCR（要 GPU，几小时）
python -m pipeline.run --stages figures --all     # 全书裁图
python -m pipeline.run --stages figures --pages 141,230
```

所有 stage 都接受 `--book <slug>`，默认取 `PUMP_KB_BOOK` 或 `modern-pump-design`。

## 各目录

| 目录 | 放什么 | 重跑成本 |
|---|---|---|
| `parse/` | MinerU 解析、页图 → `full.json` | 几小时（GPU） |
| `struct/` | 章节识别、父子块切分、章节清单 | 秒级 |
| `index/` | bge-m3 向量 + BM25 | 向量 27 分钟（CPU），BM25 秒级 |
| `figures/` | 按 bbox 裁图、图注配对 | 几分钟 |
| `tables/` | 表格区域抽取（`parts/` 是人工核过的录入源） | 秒级 |
| `qa/` | 审计与评测：公式断言、表断言、检索召回 | 秒级～1 分钟 |

## 迁移后的复现结果

2026-12-07 用迁入的代码重跑了可复现的四段，产出与旧工程**逐字节一致**：

| stage | 输出 | 结果 |
|---|---|---|
| pages | `pages.jsonl` 859 页 | SHA256 相同 |
| struct | `chunks.jsonl` 1,851 块、`sections.jsonl` 509 节 | SHA256 相同 |
| tables + curate | `tables_raw.json` 446 张、`compute/<slug>/tables.json` 54 张、`table_checks.json`（196 条单表断言 + 12 条组合断言） | SHA256 相同 |
| index（`--bm25-only`） | `bm25.pkl` 1,851 篇 | tokens 与分数完全一致 |

> `table_checks.json` 的形状在 2026-12-10 由扁平列表改为 `{"lookup": [...], "efficiency": [...]}`：断言也是书里的印刷值，和系数表一样按书存放。引擎的 `_load_checks()` 仍接受旧形状。

2026-12-09 修复了节号重号（`3.6.2` 与 `3.6.2.1` 会被 OCR 识别成同一个号），
这一步不改文本与块数，但 41 个子块的父节 id、9 个重号的 `chunk_id` 按 `~n`
后缀重新编号；`tables` 给表8-8 的修正值补了 120/210 两个锚点并新增 6 条断言；
`index` 的分词统一小写。这些都是有意的数据变更，SHA256 不再与旧产物相同。

同日还修复了语料的两类 OCR 问题（见 `pipeline/textfix.py` 与 `docs/data/corpus.md`
的「修复记录」）：`equation_inline` 内容已带 `$` 时不再二次包裹（`$$` 不成对
从 2 降到 0）；速度符号 `\nu`、`\upsilon`/`υ` 按上下文改回 `v`（p54 的 Ne 公式
保留分子黏度），`η_ν` 改 `η_v`，p833 温度换算补回分子撇号 `ν'/ν`。`\nu` 由 104 处降至 24 处，余下均为黏度、
蒸汽或 Re 分母。符号修正在装箱之后进行，块数 1,851 与 `chunk_id` 保持不变；
索引需按新文本重跑一次。

`parse` 与 `figures` 需要 GPU / PDF 渲染，只做了入口装配检查（路径解析正确），未重跑。

## 注意

- `full.json` 在 `data/work/<slug>/mineru/`，约 8 MB（不含 base64 图片），**不进 git**；丢了要重跑 OCR。
- `tables/parts/*.py` 是 54 张表的**源码**，`tables.json` 由它生成。改表要改 parts，不要改 json。
- `build_tables.py` 里还留着泵书第 8 章的表内联定义（它是这本书的录入脚本，不是通用工具）；
  将来第二本书的表格应放进 `parts/`，而不是往这个文件里堆。
- `parse` 依赖 MinerU 与 `mineru` CLI；`figures` 依赖 `pypdf` + `Pillow`；其余只需标准库 + numpy。
