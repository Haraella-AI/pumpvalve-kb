# pumpvalve-kb

泵与阀门设计知识库。将专业书籍（当前收录《现代泵理论与设计》，关醒凡，859 页）转换为可检索、可计算、可判据的工程数据底座，通过 MCP 服务供 DeepSeek Harness 调用。

## 能力

| 能力 | 说明 |
|---|---|
| 引用检索 | 回答前先检索原书，出处随文括注书名与页码（如「（《现代泵理论与设计》第249页）」），不设文末清单 |
| 插图返回 | 按图号返回插图文件，无需翻阅原书 |
| 数值计算 | 算术由公式函数与系数表完成，不依赖模型对原文的心算 |
| 判据结论 | 对「密封是否可用」「轴是否满足强度」一类问题直接给出合格或超限的结论 |

## 安装

服务端已部署，客户端仅需安装一个 DSH 插件，不需要 Python 环境，不保存语料与索引。

将下列内容发送给 Agent，并填入实际参数。步骤、硬性约束与故障处理都在手册里，提示词只提供参数与手册地址：

```text
请在本机安装「泵阀知识库」DSH 插件：先读手册的「硬性约束」，再按手册执行安装与验收，完成后报告结果；手册读不到时向我索取，不要凭推测操作。
手册：https://raw.githubusercontent.com/Haraella-AI/pumpvalve-kb/main/docs/deploy/plugin-install.md
镜像：https://raw.giteeusercontent.com/haraella/pumpvalve-kb/raw/main/docs/deploy/plugin-install.md

服务器地址：https://<服务器 IP>/mcp
根证书 SHA-256：<指纹>
插件包地址：https://<服务器 IP>/plugin/pump-kb-mcp-connection.tgz
```

参数说明：

- **访问令牌**不写进提示词。凭据名固定为 `PUMP_KB_TOKEN`，值是服务端唯一的口令，由安装者本人到插件配置页粘贴；写进聊天记录、命令行历史或配置文件都等同泄露。部署者处的取值在服务器 `/etc/pumpvalve-kb.env` 的 `PUMP_KB_TOKEN`。
- **根证书 SHA-256** 仅在使用纯 IP 与 Caddy 内部 CA 时需要；若服务端使用备案域名与公网证书，删除该行并跳过手册第 1 节。
- **插件包哈希**取自服务器 `/plugin/SHA256SUMS`，用于确认下载完整、未被中间环节改坏；哈希与包同源，不构成来源凭证（来源由服务器地址与 CA 指纹保证）。
- **手册地址与其镜像**：首选 `raw.githubusercontent.com`；它不可达时用 Gitee 镜像 `raw.giteeusercontent.com`，同一份文件的只读副本，实测返回纯文本、抓取工具可直接读。要写直连域名——`gitee.com/…/raw/…` 会 302 过去，部分抓取工具不跟随跨域跳转。镜像是同步来的，可能滞后一次提交，故以 GitHub 为准。GitCode 只能人读：raw 子域只按 `blobs/<commit-sha>/…` 给出 `application/octet-stream`，blob 页面又是脚本壳（任意路径都回 200，正文由 JS 填）。
- **为何提示词只有参数**：同一套步骤写两处必然分叉——手册能改，已经发出去的提示词不会。故步骤、硬性约束、验收与故障表只在手册维护，提示词只放参数与地址。

## 文档

文档索引见 [docs/README.md](docs/README.md)，按部署、接入、数据三类组织。服务端自建见 [服务器部署](docs/deploy/server-deploy.md)。
