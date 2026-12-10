# 文档索引

文档按用途分为部署、接入、数据三类。项目定位与安装入口见根目录 [README](../README.md)。

## 部署

| 文档 | 适用场景 |
|---|---|
| [服务器部署](deploy/server-deploy.md) | 在 Linux 服务器上从零搭建服务端。覆盖无 Docker、纯 IP、轻量档的完整路径，含 `default_sni` 等仅在使用 IP 时出现的配置问题 |
| [插件安装](deploy/plugin-install.md) | 在客户端安装 DSH 插件。依次为信任证书、下载并校验 `.tgz`、安装插件包、配置连接、验收；安装机不需要 GitHub 仓库，也不用 `link:` |

## 接入

| 文档 | 适用场景 |
|---|---|
| [MCP 接口](integration/mcp-api.md) | 了解 8 个工具的参数与返回值、服务端强制的回答规则、HTTP 服务形态 |

## 数据

| 文档 | 适用场景 |
|---|---|
| [语料](data/corpus.md) | 了解书籍的解析结果、检索块的切分规则、插图的裁剪方式、已知的识别缺陷 |
| [检索](data/retrieval.md) | 修改检索策略、重建索引、查阅召回评测结果 |
| [系数表](data/tables.md) | 新增或修改系数表，核对某张表的数据来源与原书印刷错误 |
| [公式](data/formulas.md) | 新增或修改公式，核对公式的书页出处与断言 |

## 本地开发环境

仅在修改代码、运行测试或重建索引时需要完整环境；服务端与客户端均不需要 Python。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 -Tier dev
```

```bash
bash scripts/bootstrap.sh light
```

`-Tier` 可选 `light`、`full`、`pipeline`、`dev`。`light` 约 80 MB，仅支持 BM25 检索；`full` 与 `dev` 约 3 GB，增加向量检索；`pipeline` 另需安装 MinerU。安装完成后自动执行自检，此后可随时运行 `.venv/Scripts/python.exe scripts/check_env.py` 检查依赖、语料、索引与数据资产。

## 仓库结构

| 目录 | 内容 |
|---|---|
| `books/` | 语料。一本书一个目录，含 `pages/`、`sections/`、`chunks/`、`figures/`、`tables/`；原始 PDF 不纳入版本库 |
| `pipeline/` | 离线建库，按阶段分为 `parse/`、`struct/`、`index/`、`figures/`、`tables/`、`qa/`，运行需要 MinerU 与 GPU |
| `compute/` | 可执行知识资产。通用机制在 `kernel/`；**一本书一个目录** `compute/<slug>/`，自带引擎实例与数据（公式 94 条、系数表 54 张），书归属由目录名派生，`compute/__init__.py` 负责跨书派发。纯 Python 实现，不依赖服务端或模型 |
| `server/` | 在线 MCP 服务，含 `common/`（数据加载、分词、版本、启动预检）与 `pump/`（8 个工具） |
| `plugin/` | DSH 插件包，含清单、连接配置、中英文案与图标 |
| `deploy/` | 部署文件，含 `Dockerfile`、`docker-compose.yml`、`Caddyfile*`、`pump-kb.service` |
| `data/` | 构建产物，不纳入版本库，含 `index/`、`models/`、`work/` |
| `scripts/` | `bootstrap.ps1`、`bootstrap.sh` 用于安装依赖，`check_env.py` 用于自检 |
| `tests/` | 契约测试与端到端测试，如 `test_compute.py`、`test_http.py`、`test_tools.py` |

## 约定

- 文档路径使用 ASCII：`docs/deploy/`、`docs/integration/`、`docs/data/`，中文标题只写在文档首行。这样链接与命令行、Agent 之间的粘贴都不必做百分号转义。
- 目录名使用 ASCII 字符，中文书名写在 `book.yaml` 的 `title` 字段。
- `compute/` 只依赖标准库与 `compute/<slug>/` 下的数据，不依赖服务端、网络与模型，以便服务端、建库脚本与测试共同复用。
- 纳入版本库的内容为文本语料、插图、已核对的公式与系数表；索引、模型权重与 PDF 原件不纳入。
