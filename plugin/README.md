# 泵阀知识库 — DSH MCP 连接

把服务器上的泵阀设计知识库接进 DSH。**本机不需要 Python，也不存语料**：插件只负责带 token 连远端。

> 装一台新机器：步骤见 [插件安装](../docs/deploy/plugin-install.md)；想让 Agent 自己装完并带你配置，
> 把仓库根目录 [README](../README.md) 里那段提示词整块发给它。

- 服务器：`server/pump/server.py`（streamable-http + Bearer）
- 语料：由服务器决定——`search_book` 的 `books` 字段能看到本次检索覆盖的书
- 计算：检索结果与整页都带 `scripted`（本页已脚本化的公式 / 表），有多少就有多少
- 工具：8 个，命名空间 `mcp__pump__*`

## 收录哪些书

**由服务器决定，不写在本插件里。** 加一本书要做的是在服务器上建库、重启服务；
插件一行不用改，也不用重装——工具清单、参数 schema、书目列表都由服务端下发。

想知道现在有哪些书，三种办法任选：

| 办法 | 看什么 |
|---|---|
| 调一次 `search_book` | 返回里的 `books` 列出本次检索覆盖的 slug |
| 看任意一条检索结果 | `book` 字段就是出处，`read_page` / `get_figure` 可把它传回去 |

页码与图号只在书内唯一，所以 `read_page` / `get_figure` 的 `book` 是必填的，取自
检索结果的 `book` 字段（也接受书名）；同一本书内重复图号会返回 `candidates`。
公式 id 与表号带书目前缀（`<book>:<id>`），`calculate` / `lookup_table` 不再单独传书。
出处随文括注书名与页码，如「（《现代泵理论与设计》第249页）」，不设文末清单。


## 提供的工具

**检索**

| 工具 | 作用 |
|---|---|
| `mcp__pump__search_book` | 混合检索（向量 + BM25 + RRF），返回命中片段，带该页的 `scripted`，可按学科 `scope` 收窄 |
| `mcp__pump__read_page` | 读取某本书的某一页原文（可按 `offset`/`limit` 续读），带该页已脚本化的公式与表 |
| `mcp__pump__read_section` | 读取某一节的全文（由 chunk 拼全，按 `[第N页]` 标注），带本节各页的可算资产 |
| `mcp__pump__get_figure` | 按书 + 图号取插图：**图片本身随结果返回**，题注与页码同时给出 |

**计算**

| 工具 | 作用 |
|---|---|
| `mcp__pump__search_formulas` | 跨书按关键词查可算公式（空 `query` 回章节索引），带全局 id 与参数名 |
| `mcp__pump__calculate` | 用全局 id 调用公式，返回数值 + 单位 + 书页码 + 原式 |
| `mcp__pump__search_tables` | 跨书按关键词查系数表（空 `query` 回章节索引） |
| `mcp__pump__lookup_table` | 用全局 id 查表（区间 / 插值 / 精确），带页码与勘误警告 |

计算类工具的设计意图：**不让模型照着检索到的公式文本心算**。书上的印刷值本身可能印错
（p692 的 pv 印成 4.68，实为 4.61），工具返回值才是准的。

## 前置条件

- 本机有一个插件 `.tgz`：从服务器 `/plugin/pump-kb-mcp-connection.tgz` 下载，放在
  `~/.dsh/plugin-packages/` 之类不会被清理的目录。安装机**不需要** Git，也不需要克隆或保留仓库目录。
- 用 DSH 插件页的 **Add plugin** 粘贴 `.tgz` 的绝对路径安装。**不要选「本地目录」**——
  那会把依赖记成 `link:...`，插件会在源码目录移动或删除后失效。
- 装完**保留该 `.tgz`**：profile 的依赖记的是它的绝对路径，删掉后 DSH 再装或卸任何插件都会报
  `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL`。
- 服务器已部署 `pump-kb`，且 `https://<地址>/healthz` 返回 ok
- DSH 凭据里有一条 `PUMP_KB_TOKEN`，值与服务端一致
- 纯 IP 部署用的是 Caddy 内部 CA 签的 IP 证书，本机必须信任这个 CA，否则连接会报
  `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`。证书不用登录服务器取，服务器在 `/ca.crt` 上发布：

  ```powershell
  curl.exe -k https://<地址>/ca.crt -o "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt"
  Get-FileHash "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt" -Algorithm SHA256   # 和部署者给的值比对
  [Environment]::SetEnvironmentVariable('NODE_EXTRA_CA_CERTS',
      "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt", 'User')
  ```

  `-k` 关掉了这一次的校验，所以**指纹必须核对**，对不上就不能用。设完要**重启 DSH**
  （Node 只在进程启动时读这个变量）。有备案域名、走公网证书时不需要这一步。

### token 放哪

**直接在插件配置页的「访问令牌」里粘贴即可**，和「设置 → 模型」里填 API 密钥是同一条路：
表单把值交给 `ctx.remote.credentials.set('PUMP_KB_TOKEN', 值)`，写进
`$DSH_HOME/.credentials.yaml`，**不进配置文件**。配置里只有凭据名
（`tokenRef: PUMP_KB_TOKEN`，一般不用管，表单里也不显示）。

也可以绕开界面把令牌放在 `~/.dsh/.env` 的 `PUMP_KB_TOKEN=...`——那是凭据库的回退层，改动要
**下次启动**才生效；界面里保存的凭据是热生效的，且 mcp-manager 会自动重建连接。

## 配置（图形化）

装好之后不用碰 YAML：

1. 侧栏 **插件** → 已安装插件里打开 **泵阀知识库**（`@local/pump-kb-mcp-connection`）；
2. 在 `pump-kb-mcp` 这一行点标题右侧的 **›**（行详情页）；
3. **服务地址**：填 `https://<服务器地址>/mcp`；
4. **访问令牌**：粘贴服务器的 `PUMP_KB_TOKEN` → **保存令牌**；下方的「已设置 / 未设置」是从凭据库读回的状态；
5. **连接超时**、**工具调用超时**：一般不用动 → **保存** 把地址与两个超时一起落盘。

两处保存都是即时的：令牌写凭据库、配置写 profile 的 patch，mcp-manager 随即重建连接，
不用重启、不用重装。

**恢复默认**删掉的只是用户层覆盖，值回到 `cordis.patch.yml` 里的那份默认（令牌不受影响，
它在凭据库里，要用「清除令牌」才会删）。

| 字段 | 默认 | 说明 |
|---|---|---|
| 服务地址 | 空 | 形如 `https://203.0.113.10/mcp`（文档示例地址），首次使用时填自己的服务器 |
| 访问令牌 | 未设置 | 服务器的 `PUMP_KB_TOKEN`，写进 DSH 凭据；浏览器只能看到掩码与来源 |
| 连接超时 | 60000 ms | 连接 + 首次工具发现的预算 |
| 工具调用超时 | 180000 ms | 检索要等知识库加载，`get_figure` 还要回传整张插图 |

配置值存在 profile 的 `cordis.patch.yml`（用户层），本包自带的 `cordis.patch.yml` 是默认层。
两层都由程序写，除非要做没有界面的批量部署，否则不用手改。

### 它是怎么接起来的

包里有宿主与浏览器两半：

- `index.js` 把服务器登记给 DSH 的 MCP 管理器（`ctx.mcpManager.register('pump', …)`），
  配置字段都标了 `.volatile()`——只有 volatile 字段会被投影成 settings 命名空间；
- `client.js` 往「插件」页的 `plugins.row.config` 插槽注册一个页面，键是
  `@local/pump-kb-mcp-connection#pump-kb-mcp`（包名#行 id），这就是上面那个 **配置** 入口的来源；
- 配置保存走 `form.mutate`（ConfigEditor 写回 patch 并校验 revision）；令牌保存走
  `ctx.remote.credentials.set(ref, value)`，落在凭据库，浏览器只读得回掩码与来源。

`serverName` 固定为 `pump`，所以 `mcp__pump__*` 不变；令牌始终以
`${credential:…}` 模板的形式存在，明文只落在 DSH 凭据里。

## 服务端升级时插件要不要跟着改

**绝大多数情况不用。** 工具清单、参数 schema、协议版本都由服务端下发，插件不硬编码。

| 服务端变化 | 插件 | 说明 |
|---|---|---|
| 新增一本书 | 不改 | 书目与工具清单都由服务端下发；插件文案写的是能力，不是馆藏 |
| 新增 / 删除工具 | 不改 | 服务端的工具列表通知会刷新注册；8 个变 9 个不需要动这里 |
| 工具增删参数 | 不改 | input schema 随工具定义下发 |
| 升级 MCP 协议版本 | 不改 | SDK 优先 `2026-07-28`，自动回退旧修订 |
| 重启、换容器、滚动升级 | 不改 | 连接由 MCP 管理器托管，断线自动重连 |
| 服务端提示词（INSTRUCTIONS）变长 | 不改 | DSH 默认上限 32,768 字节，超出会让连接启动失败（不是截断）；服务端 `tests/test_prompt.py` 卡在 16 KiB |
| 首次检索加载模型慢 | 不改 | 工具调用超时在图形配置里可调，默认 180 s |
| 服务暂时不可达 | 不改 | 只是这组工具暂缺，DSH 照常启动 |
| 换域名 / 换 token | **要改** | 服务地址在图形配置里改；token 改 DSH 凭据 |
| 服务端低于 1.7.0 | 兼容 | `get_figure` 只回题注与页码，没有内联图片，其余照常 |

**不要改 `serverName`。** 它是钉死的契约：`mcp__pump__*` 一旦改名，会话历史里的工具调用记录
与已配置的权限规则全部作废。多套环境请另装一个包、用不同的 `serverName`。

服务端版本与数据版本会随 `calculate` / `lookup_table` 的 `kb_version` 回传（形如
`2.2.0+d-1a2b3c4d5e`）。两台机器报出不同的值，说明数据版本不一致，而不是插件坏了。

## 验证

```bash
# 在服务器或任意能访问它的机器上
PUMP_KB_URL=https://<你的服务器>/mcp PUMP_KB_TOKEN=<token> \
  SSL_CERT_FILE=$HOME/.dsh/pki/pump-kb-ca.crt python tests/test_http.py
```

在 DSH 里问"离心泵汽蚀余量怎么计算"，应看到一次 `mcp__pump__search_book` 调用，回答在句中
括注「（《现代泵理论与设计》5.5 节，第 93 页）」，不在文末另设出处清单。

再问"90 m³/h、扬程 50 m 的单级泵，配多大电机"，应看到 `search_book` → `read_page`（p247 的
`scripted` 同时给出 `shaft_power`、`motor_power` 与 `t8_9_k`）→ `calculate` / `lookup_table`
的调用序列，且每一步都带页码。

问"图6-26 那条曲线说明什么"，`get_figure` 会把图片直接带回对话里，不需要访问服务器文件系统。

## 本机联调（stdio）

改服务端代码时，可以不起 HTTP、桌面端直连本仓库：

```yaml
transport: stdio
command: '<repo>/.venv/Scripts/python.exe'
args: ['<repo>/server/pump/server.py']
cwd: '<repo>'
```

要求本机装了 Python 与 `requirements/full.txt`（`scripts/bootstrap.ps1 -Tier full`）。
**不要**把它当生产形态：每台机器各存一份语料和索引，就会出现"甲和乙都带页码、数字却不同"的版本漂移。

发布插件包：在仓库根目录运行 `python scripts/pack_plugin.py`，产物在 `data/release/plugin/`
（脚本自带产物校验，失败即非零退出）。上传到 `/srv/pump-kb/plugin/` 的步骤见
`docs/deploy/server-deploy.md` 第 8 节。

## 排错

| 现象 | 原因 |
|---|---|
| 安装后 Source 是 `link:...` | 用了「本地目录」安装；卸载后改用 `.tgz` |
| 找不到 `plugin/` 目录 | 安装不依赖仓库；从服务器 `/plugin/` 下载 `.tgz` |
| 装别的插件报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL` | 安装本插件用的 `.tgz` 被删除或移动；放回原路径，或先卸载本插件再重装 |
| 工具不出现 | 服务器不可达；或凭据缺 `PUMP_KB_TOKEN`（日志会写 `waiting-credentials`） |
| 调用 401 | 凭据里的 token 与服务端不一致 |
| 调用 421 | 服务端设了 `PUMP_KB_ALLOWED_HOSTS` 却没列上你的域名 |
| 首次检索很慢 | 服务端在加载 bge-m3（约 40 s），之后毫秒级 |
| 报 `kb_version` 不一致 | 数据版本不同，不是连接问题 |
