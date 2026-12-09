# 插件安装

服务端运行于服务器，客户端只装一个 DSH 插件。插件以 `.tgz` 包安装：DSH 把包解压到当前 profile 的 `node_modules`，形成独立副本，依赖记录为 `file:...tgz`，**不会用 `link:` 指向源码目录**。

因此安装机不需要 Git，不需要克隆仓库，安装后也不要求仓库目录长期存在。没有本机仓库时，从服务器的 `/plugin/` 下载同一个 `.tgz` 即可。

```
本机 DSH ──HTTPS + Bearer──▶ Caddy :443 ──▶ pump-kb :8848
```

## 前置条件

| 项目 | 获取方式 |
|---|---|
| 服务器地址 | 由部署者提供，形如 `https://<服务器 IP>/mcp` |
| 访问令牌 | 由部署者提供，取自服务器 `/etc/pumpvalve-kb.env` 的 `PUMP_KB_TOKEN` |
| 插件包 | 从 `https://<服务器 IP>/plugin/pump-kb-mcp-connection.tgz` 下载，或由部署者直接提供 `.tgz` |
| 根证书指纹 | 使用纯 IP 部署时由部署者提供，见第 1 节 |

## 硬性约束

以下三条一旦违反，后果不可逆，且报错不会指向真实原因。安装前先读，过程中不得省略。

1. **用 `.tgz` 安装，不用「本地目录」。** 后者把依赖记成 `link:`，指向源码目录；源码一移动或删除，插件在下次重启后即失效（第 3 节）。
2. **装完保留那个 `.tgz`。** profile 的依赖记的是它的绝对路径，删除后 DSH 再装、卸任何插件都会报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL`，而这条报错不会提示「你删了一个下载文件」（第 2.1 节末）。
3. **令牌不经聊天传递。** 不进给 Agent 的提示词，不进命令行（shell 历史与进程参数都会留痕），也不写进配置文件；由安装者本人在配置页粘贴（第 4 节）。

第 1 条违反后先卸载再重装；第 2 条违反后把同名文件放回原路径，想不起路径时同样先卸载再重装。两条的处置细节都在第 6 节故障对照里。

## 1. 信任服务器证书（仅有 IP、无备案域名时）

使用备案域名与公网证书时跳过本节。纯 IP 部署的证书由 Caddy 内部 CA 签发，不在公网信任链内，Node 会报 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`。

### 1.1 获取证书

此时本机尚未信任该证书，只能关闭本次校验：

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.dsh\pki" | Out-Null
curl.exe -k https://<服务器 IP>/ca.crt -o "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt"
```

```bash
mkdir -p ~/.dsh/pki
curl -k https://<服务器 IP>/ca.crt -o ~/.dsh/pki/pump-kb-ca.crt
```

### 1.2 核对指纹

`-k` 关闭了传输校验，指纹比对是唯一的安全依据，不可省略。向部署者索取 SHA-256 值，与本地文件比对：

```powershell
Get-FileHash "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt" -Algorithm SHA256
```

```bash
sha256sum ~/.dsh/pki/pump-kb-ca.crt
```

指纹不一致时必须终止操作，所获取的证书并非服务器所签发。

### 1.3 配置信任

Node 不读取系统证书库，只能通过环境变量指定证书文件：

```powershell
[Environment]::SetEnvironmentVariable('NODE_EXTRA_CA_CERTS',
    "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt", 'User')
```

设置后必须重启 DSH。Node 仅在进程启动时读取该变量。

## 2. 获取插件包

### 2.1 从服务器下载（推荐，本机不需要 GitHub 仓库）

证书已信任后，用 CA 校验下载；Windows 的 curl 使用 schannel，需带 `--ssl-no-revoke`。
下载到固定目录 `~/.dsh/plugin-packages/`，**不要放进 Downloads**——这个文件装完必须保留（原因见本节末）。

```powershell
$ca  = "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt"
$dir = "$env:USERPROFILE\.dsh\plugin-packages"
New-Item -ItemType Directory -Force $dir | Out-Null
curl.exe --ssl-no-revoke --cacert $ca `
  https://<服务器 IP>/plugin/pump-kb-mcp-connection.tgz -o "$dir\pump-kb-mcp-connection.tgz"
curl.exe --ssl-no-revoke --cacert $ca `
  https://<服务器 IP>/plugin/SHA256SUMS -o "$dir\SHA256SUMS"
$want = (Select-String -Path "$dir\SHA256SUMS" -Pattern 'pump-kb-mcp-connection\.tgz$').Line.Split()[0]
$got  = (Get-FileHash "$dir\pump-kb-mcp-connection.tgz" -Algorithm SHA256).Hash.ToLower()
if ($got -ne $want) { throw "SHA256 校验失败，停止安装" }
"$dir\pump-kb-mcp-connection.tgz"   # 第 3 节要粘贴的绝对路径
```

```bash
mkdir -p ~/.dsh/plugin-packages
curl --cacert ~/.dsh/pki/pump-kb-ca.crt -fL \
  https://<服务器 IP>/plugin/pump-kb-mcp-connection.tgz \
  -o ~/.dsh/plugin-packages/pump-kb-mcp-connection.tgz
curl --cacert ~/.dsh/pki/pump-kb-ca.crt -fL \
  https://<服务器 IP>/plugin/SHA256SUMS -o ~/.dsh/plugin-packages/SHA256SUMS
cd ~/.dsh/plugin-packages && sha256sum -c SHA256SUMS --ignore-missing
```

校验不通过时不得安装。哈希与包由同一台服务器经同一通道提供，它能证明**下载完整、没被中间环节改坏**，不能证明来源——来源由服务器地址与第 1 节的 CA 指纹保证。使用公网证书的域名部署时，去掉 `--cacert` 和 `--ssl-no-revoke`，让系统正常校验。

若服务器没有 `/plugin/` 路由，见 [服务器部署](server-deploy.md) 第 8 节“发布插件包”；在部署者补上之前，也可直接索取 `.tgz`。

> **这个 `.tgz` 装完不得删除或移动。** DSH 把 profile 的依赖记成该文件的绝对路径（`file:...tgz`）：包内容已复制进 `node_modules`，但后续任何插件操作（装别的插件、更新、重装）都要回读它。删掉后这些操作会失败并报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL`，而这条报错不会提示"你删了个下载文件"。万一手滑删了：放回同名文件到原路径即可；想不起原路径时，先在插件页卸载本插件，再按第 3 节重装。

### 2.2 有仓库时自行打包

仓库里带打包脚本，产物与服务器发布的一致：

```bash
python scripts/pack_plugin.py
```

输出在 `data/release/plugin/`：

- `pump-kb-mcp-connection-<version>.tgz`：带版本号，便于归档
- `pump-kb-mcp-connection.tgz`：稳定别名，文档中的下载名
- `SHA256SUMS`：上面两个文件的校验值

脚本在打包前后各校验一次（声明要发布的文件是否真的进了包、解包回读是否与源文件一致），失败即非零退出且不留半成品。打包只需要 Python，不需要 Node 或 pnpm。安装仍然用第 3 节的 `.tgz`，不要改回"本地目录"；同样要放在不会被清理的目录并保留。

### 2.3 由部署者直接提供

无法访问服务器 `/plugin/`、本机也没有仓库时，让部署者发送 `pump-kb-mcp-connection.tgz` 及其 SHA-256；收到后同样先核对哈希，并把它放到 `~/.dsh/plugin-packages/` 之类不会被清理的目录。

## 3. 安装插件包

**图形界面**：侧栏「插件」→「Add plugin / 添加插件」→ 在输入框粘贴 `.tgz` 的**绝对路径** → 安装 → 启用。

**由 Agent 安装**（Agent 具备 `plugin_manager` 工具时）：

```
plugin_manager  action: install_bundle   target: <tgz 的绝对路径>
```

安装完成后，「已安装插件」中应出现名称为「泵阀知识库」、包名为 `@local/pump-kb-mcp-connection`、标识为 `pump-kb-mcp` 的条目。其 **Source** 应为 `file:...pump-kb-mcp-connection.tgz`，不能是 `link:`。Source 里显示的就是第 2 节下载的那个文件的绝对路径——装完请保留该文件（原因见 2.1 节末）。

> 不要用「本地目录 / Local directory」方式安装。那会把 profile 依赖记成 `link:...`，指向源码目录；源码一移动，插件在下次重启后就会失效。若已经装成 `link:`，先卸载，再按本节用 `.tgz` 重装。

## 4. 配置连接

1. 侧栏「插件」→ 打开「泵阀知识库」卡片，进入插件包详情页；
2. 点击 `pump-kb-mcp` 一行标题右侧的 `›`，进入配置页；
3. 在「服务地址」处填写 `https://<服务器 IP>/mcp`；
4. 在「访问令牌」处粘贴令牌值，保存令牌（地址与两个超时用页面底部的「保存」落盘）。

两类配置的存储位置与生效方式不同：

| 内容 | 存储位置 | 生效方式 |
|---|---|---|
| 访问令牌 | DSH 凭据库 `$DSH_HOME/.credentials.yaml` | 立即生效，连接管理器自动重连 |
| 服务地址与两个超时 | profile 的 `cordis.patch.yml` | 立即生效，插件重新登记连接 |

令牌只填写值本身，`Bearer ` 前缀由插件拼接。配置文件中只出现凭据名 `tokenRef: PUMP_KB_TOKEN`，不出现明文。

> 令牌是服务端唯一的口令：服务端只监听 `127.0.0.1`，凭据一出即等于把整个知识库交给对方。因此不要经聊天传递——不写进给 Agent 的提示词，也不放进命令行（shell 历史与进程参数都会留下它）。由安装者本人从部署者处取得后，直接在配置页粘贴。

## 5. 验收

在 DSH 中提问「离心泵汽蚀余量怎么计算」，应观察到一次 `mcp__pump__search_book` 调用，且回答在句中括注「（《现代泵理论与设计》5.5 节，第 93 页）」，不设文末出处清单。

需要命令行核验时，可运行仓库的网络验收脚本。该脚本依赖 `tests/`，仅在完整仓库中可用：

```bash
PUMP_KB_URL=https://<服务器 IP>/mcp PUMP_KB_TOKEN=<token> \
  SSL_CERT_FILE=$HOME/.dsh/pki/pump-kb-ca.crt python tests/test_http.py
```

脚本依次探测 `/healthz`、验证未携带令牌时返回 401、列出 7 个工具、执行 `calculate` 与 `lookup_table`、获取插图并校验 PNG 文件头，最后一行输出 `通过` 即为成功。

也可调用 `list_mcp_resources(server="pump")`，能够返回结果（即使为空列表）即表示连接正常。

## 6. 常见故障对照

| 现象 | 含义 | 处理 |
|---|---|---|
| 安装后 **Source** 显示 `link:...` | 用了「本地目录」安装 | 卸载，按第 3 节用 `.tgz` 重装 |
| 本机没有仓库、找不到 `plugin/` | 安装不依赖本机仓库 | 按第 2.1 节从服务器 `/plugin/` 下载 |
| 装别的插件时报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL` | 当初安装本插件的 `.tgz` 被删除或移动，而 profile 的依赖仍指向它 | 把同名文件放回原路径；想不起路径时先卸载本插件，再按第 3 节重装 |
| `/plugin/...` 返回 404 | 服务器还没发布插件包，或 Caddyfile 缺 `/plugin/*` 路由 | 部署者按[服务器部署](server-deploy.md)第 8 节“发布插件包”补上 |
| `SHA256SUMS` 与下载文件不一致 | 下载被中间环节改坏，或服务器上的发布文件被覆盖过 | 重新下载；仍不一致时停止安装并报告部署者 |
| `pump-kb-mcp` 一行没有 `›` | 浏览器侧未完成注册 | 重启 DSH；仍无该入口时查看插件列表中的错误信息 |
| 工具列表中缺少 `mcp__pump__*` | 连接未建立：地址未填、令牌未设或服务器不可达 | 先调用 `list_mcp_resources`，再检查配置页中的「已设置」状态 |
| 报 `server is disconnected` | 凭据未解析，或 TLS 校验未通过 | 重新保存令牌；确认 `NODE_EXTRA_CA_CERTS` 已生效（需重启 DSH） |
| 报 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY` | 未信任服务器证书 | 执行第 1 节，并重启 DSH |
| 请求返回 401 | 令牌错误，或将 `Bearer ` 前缀写入了令牌 | 令牌只填写值本身 |
| 请求返回 421 Misdirected Request | 服务端设了 `PUMP_KB_ALLOWED_HOSTS` 但没列上反代转发的 Host | 补上域名，或清空该变量 |
| 获取证书时 `curl` 报 `schannel: … SEC_E_NO_CREDENTIALS` | 与服务器无关：受限沙箱中的 shell 无法访问系统加密凭据 | 将同一命令移至普通终端执行 |

## 7. 升级、更换与卸载

- **修改插件代码**：运行 `python scripts/pack_plugin.py` 重新打包，再按第 3 节安装新 `.tgz`；安装副本不会跟随源码变化。
- **更新插件包**：下载新版本并**另存为带版本号的新文件名**（`pump-kb-mcp-connection-<新版本>.tgz`，放在 `~/.dsh/plugin-packages/`），不要覆盖已安装的那个文件；然后在插件页卸载旧包，再按第 3 节安装新文件。服务地址与令牌保留，不用重新填写。
- **更换服务器地址**：在配置页修改「服务地址」并保存。
- **更换令牌**：服务器修改 `/etc/pumpvalve-kb.env` 并重启，客户端在配置页重新保存令牌。
- **卸载**：在插件页移除该插件包。只删除 profile 里的安装副本，不会影响服务器或任何源码目录。
