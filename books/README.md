# books/ —— 一本书一个目录

目录名即书目 slug（ASCII），中文书名写在 `book.yaml` 里。加书只加目录，不改代码。

## book.yaml 必填字段

| 字段 | 含义 | 例 |
|---|---|---|
| `slug` | 书目标识，**必须与目录名一致** | `modern-pump-design` |
| `title` | 中文书名（回答里引用它） | `现代泵理论与设计` |
| `domains` | 这本书讲哪些学科 | `[pump, mechanical]` |
| `applies_to` | 能被哪些 MCP 服务检索（服务域） | `[pump]` |

选填：`authors`、`publisher`、`year`、`pages`、`language`、`isbn`、`source`、`stages`、`notes`。

## domains 与 applies_to 的区别

这两个字段回答的是不同问题，别混用：

- **`domains` = 内容属于什么学科**。决定“查机械资料时要不要带上这本书”。
  一本书可以有多个学科——泵书里讲了强度、临界转速、轴封、材料，所以它同时是 `pump` 和 `mechanical`。
- **`applies_to` = 哪个服务默认能用它**。决定“泵服务启动时加载哪几本”。
  泵书默认只服侍泵服务（`[pump]`）；哪天阀服务也要查它的密封章节，再显式加 `valve`。

检索时的筛选是**两个条件的交集**：

```
书.applies_to 含 "pump"  且  书.domains ∩ 请求的 scope ≠ ∅
```

`scope` 留空表示不限学科，于是泵服务拿到的是“所有服侍泵的书”。

## 加一本书的步骤

1. `mkdir books/<slug>`，把原书放进 `source/`（不进 git）；
2. 写 `book.yaml`，至少填四个必填字段；
3. 跑 `pipeline/` 生成 `pages/`、`sections/`、`chunks/`、`figures/`；
4. 跑 `pipeline/index` 生成 `data/index/<slug>/`（bm25.pkl + embeddings.npy）；
5. 重启服务。`search_book` 会自动把新书纳进来，结果里用 `book` 字段区分。

## 为什么缺字段要直接报错

早期版本的学科信息藏在目录名和代码 if/else 里，加第二本书时只能靠猜。
现在 `catalog.load_book()` 遇到缺 `domains` / `applies_to` 会抛 `ValueError` 并指出文件路径——
宁可启动失败，也不要让检索范围悄悄变成“猜的”。

## 当前书目

| slug | 书名 | domains | applies_to |
|---|---|---|---|
| `modern-pump-design` | 现代泵理论与设计（关醒凡，2011，859 页） | pump, mechanical | pump |
