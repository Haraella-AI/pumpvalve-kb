# data/ —— 构建产物（不进版本库）

本目录由 `scripts/build_kb.py` 生成，`.gitignore` 已整体忽略，**唯一的例外是本说明**。
换机器或新克隆后目录为空是正常的，重跑构建即可恢复。

| 子目录 | 内容 | 重建方式 |
|---|---|---|
| `index/` | `embeddings.npy`、`bm25.pkl` | `python scripts/build_kb.py --index` |
| `release/` | 版本化数据包 `pumpvalve-kb-data-YYYY.MM.DD.zip` + `manifest.json` | `python scripts/release_data.py` |
| `work/` | 解析中间件、调试输出 | 一次性，可随时删 |

## manifest.json 的作用

服务端启动时读它，算出 `kb_version`（数据版本 + 代码版本），随 `calculate` / `lookup_table` 的返回值一起回传。
本机部署时靠它发现「同事 A 和新同事 B 用的不是同一版数据」——这是比服务器宕机更隐蔽的故障。

格式约定：

```json
{
  "data_version": "2026.12.05",
  "books": ["modern-pump-design"],
  "tables": 54,
  "formulas": 94,
  "chunks": 1851,
  "built_at": "2026-12-05T14:00:00+08:00"
}
```
