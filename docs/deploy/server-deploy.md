# 服务器部署

本文档依据一次真实部署整理，按顺序执行可得到 `/healthz` 返回正常、7 个工具均可调用的实例。

| 项目 | 取值 |
|---|---|
| 操作系统 | Ubuntu 26.04（2 核、1.7 GB 内存、40 GB 磁盘） |
| Python | 3.14.4，系统自带 |
| 容器 | 不使用 Docker（镜像仓库不可达），改以 systemd 与 venv 运行 |
| 部署档位 | 轻量档（BM25） |
| 入口 | Caddy 2.6.2 反向代理 443 端口，以 `tls internal` 签发 IP 证书 |

## 1. 选择部署档位

| 档位 | 内存要求 | 检索能力 | 依赖清单 |
|---|---|---|---|
| 轻量档 | ≥ 512 MB（实测常驻 220 MB） | BM25 词法检索 | `requirements/light.txt` |
| 全量档 | ≥ 4 GB（bge-m3 常驻约 2.1 GB） | 向量检索与 BM25 混合 | `requirements/full.txt` |

内存为 1.7 GB 的机器只能使用轻量档，全量档会在首次检索时被 OOM 终止。轻量档召回率为 93%，将 `top_k` 由 5 提高到 8 后达到 100%，可满足公式与系数表的查询需求。

## 2. 前置条件

- Ubuntu 22.04 及以上。
- 安全组仅需放行 **22**（SSH）与 **443**（HTTPS）端口。
- 已备案域名可配合 `deploy/Caddyfile` 使用公网证书，从而免除客户端信任证书的步骤（见第 7 节末段）。

## 3. 上传代码

```bash
apt-get install -y git
git clone <仓库地址> /opt/pumpvalve-kb      # 私有仓库需要 deploy key 或 PAT
cd /opt/pumpvalve-kb
id pumpkb >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin pumpkb
```

克隆所得不含索引。`data/index/` 属于构建产物，已列入 `.gitignore`，因此第 5 节必须先构建一次索引，否则服务虽能启动，首次检索时将报告索引缺失。

若本机已有完整仓库，可将代码打包后上传：使用 `tar` 排除 `.venv`、`.git`、`data/models`、`data/work`、`books/*/source`，压缩包约 47 MB。此方式包含 `data/index/`，可跳过第 5 节的索引构建。

## 4. 配置 Python 环境

Ubuntu 的 `python3 -m venv` 常因未安装 `ensurepip` 而失败。应先安装对应版本的 venv 组件：

```bash
apt-get update && apt-get install -y python3.14-venv   # 版本号由 python3 -V 确定，部分发行版包名为 python3-venv
```

随后执行仓库自带的引导脚本，完成创建虚拟环境、安装依赖，并在索引缺失时构建 BM25 索引：

```bash
bash scripts/bootstrap.sh light
```

## 5. 构建索引与自检

使用 `bootstrap.sh` 安装时索引已构建完成；手工创建虚拟环境时需补充执行下列命令，耗时约 4 秒：

```bash
.venv/bin/python -m pipeline.run --stages index --bm25-only
# book: modern-pump-design | chunks: 1851 | done: data/index/modern-pump-design
```

产物为 `data/index/<slug>/bm25.pkl`（约 6.3 MB）、`chunk_ids.json` 与 `index_meta.json`，与在开发机构建的产物字节一致。索引按书分目录存放，第二本书不会覆盖第一本。

随后创建运行目录、变更归属并执行自检。**两步顺序不可颠倒**：须先 `mkdir` 再 `chown`，否则 `data/work` 归属 root，服务（`User=pumpkb`）写入时将报 EACCES。

```bash
mkdir -p data/work                       # systemd 的 ReadWritePaths 指向该目录
chown -R pumpkb:pumpkb /opt/pumpvalve-kb
sudo -u pumpkb /opt/pumpvalve-kb/.venv/bin/python -m server.pump.server --check
```

自检应输出全部为 OK（轻量档下 `sentence_transformers` 与 `model` 两项为 WARN）且退出码为 0。其中 `pages 859 行`、`chunks 1851 行`、`index:bm25`、`compute:tables 54 张（本书）`、`compute:formulas 94 条（本书）` 为硬性指标。

`kb_version` 是语料（含 `book.yaml`、`pages.jsonl`、`chunks`、`sections`、`figures.jsonl`）、系数表与公式代码的内容哈希，形如 `2.1.0+d-1a2b3c4d5e`，判据是退出码而非具体取值。`server/common/version.py` 在哈希前把行尾归一成 LF，因此经 Windows 工作区打包上传（CRLF）与直接克隆（LF）算出的值相同（`.gitattributes` 也统一为 LF）。

## 6. 配置令牌与服务单元

```bash
umask 077
TOKEN=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')
printf 'PUMP_KB_TOKEN=%s\n' "$TOKEN" > /etc/pumpvalve-kb.env
chmod 600 /etc/pumpvalve-kb.env
cat /etc/pumpvalve-kb.env          # 客户端需使用同一令牌
```

`deploy/pump-kb.service` 可直接使用，其中两处不应修改：

- 服务仅绑定 `127.0.0.1:8848`，公网入口只有 Caddy 的 443 端口。
- `ReadWritePaths=-/opt/pumpvalve-kb/data/work` 中的 `-` 不可省略。`data/work` 不在版本库中，新克隆的机器上没有该目录，省略后 systemd 会以路径不存在为由拒绝启动。

```bash
cp deploy/pump-kb.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now pump-kb
curl -s http://127.0.0.1:8848/healthz
# {"status":"ok"}
```

## 7. 配置 TLS（仅有 IP、无备案域名时）

```bash
apt-get install -y caddy        # Ubuntu 源中为 2.6.2，满足要求
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy
cp deploy/Caddyfile.ip /etc/caddy/Caddyfile
sed -i 's/203\.0\.113\.10/<服务器公网 IP>/g' /etc/caddy/Caddyfile   # 替换模板中的示例地址
caddy validate --config /etc/caddy/Caddyfile
systemctl restart caddy && systemctl is-active caddy
```

Caddyfile 首部必须包含 `default_sni` 指令：

```
{
	default_sni <服务器公网 IP>
}
```

TLS 的 SNI 字段只接受主机名，客户端以 IP 直连时不发送 SNI。缺少该指令时，Caddy 会改用连接的本机地址选择证书；云主机的公网 IP 经 NAT 映射，网卡上只有 `172.16.x.x`，因而始终无法匹配仅签发了公网 IP 的证书，握手阶段即中断，客户端只看到 `UNEXPECTED_EOF_WHILE_READING`，表现与防火墙拦截相似，难以定位。

证书由 Caddy 内部 CA 签发，不属于公网信任链。`Caddyfile.ip` 在 `/ca.crt` 路径发布根证书，使安装插件的人员无需 SSH 登录即可获取，该 handler 不应删除。它还通过 `/plugin/*` 发布客户端插件包，静态目录同为 `/srv/pump-kb/`，发布步骤见第 8 节。证书文件从 `/srv/pump-kb/` 读取，须先复制到位：

```bash
mkdir -p /srv/pump-kb
cp /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt /srv/pump-kb/ca.crt
chmod 644 /srv/pump-kb/ca.crt
sha256sum /srv/pump-kb/ca.crt      # 该指纹需随服务器地址一并提供给安装者
```

CA 重新生成时须重新执行上述复制。

在服务器本机自测时必须指定 Host 头，否则会得到误判为成功的结果：

```bash
curl -k -H 'Host: <服务器公网 IP>' https://127.0.0.1/ca.crt | head -1
```

省略 `-H` 时请求的 Host 为 `127.0.0.1`，无法匹配 `https://<公网 IP>` 站点，Caddy 交由默认的空处理器处理，返回 200 而响应体为 0 字节。

客户端的证书获取与信任配置见 [插件安装](plugin-install.md) 第 1 节。已备案域名不应采用本节方案，应改用 `deploy/Caddyfile`（`{$PUMP_KB_DOMAIN}`），由 Caddy 自动申请公网证书，客户端无需额外配置。

## 8. 发布插件包

必须先发布插件包，客户端才有东西可装：服务端的 `/healthz` 通了并不代表 `/plugin/` 有内容。

客户端从 `/plugin/` 下载 `.tgz`，DSH 以**副本**方式装进 profile 的 `node_modules`，依赖记为 `file:`，不是 `link:`。因此安装机不需要 Git，也不需要保留仓库目录。`deploy/Caddyfile.ip` 与 `deploy/Caddyfile` 都带 `/plugin/*` 静态路由，对应目录 `/srv/pump-kb/plugin/`。

该路由**不做鉴权**，包里只有插件代码与默认配置，不含令牌（令牌存在客户端的凭据库里）。这个目录只放 `.tgz` 与 `SHA256SUMS`，不要塞别的东西。

```bash
# 开发机（仓库根目录）：生成版本包、稳定别名与 SHA256SUMS
python scripts/pack_plugin.py
scp data/release/plugin/pump-kb-mcp-connection*.tgz \
    data/release/plugin/SHA256SUMS root@<服务器>:/tmp/

# 服务器：放到 Caddy 的静态目录
install -d -m 755 /srv/pump-kb/plugin
install -m 644 /tmp/pump-kb-mcp-connection*.tgz /tmp/SHA256SUMS /srv/pump-kb/plugin/
curl -k -H 'Host: <服务器公网 IP>' https://127.0.0.1/plugin/SHA256SUMS
```

最后一条应打印两行哈希，分别对应 `pump-kb-mcp-connection-<version>.tgz` 与 `pump-kb-mcp-connection.tgz`。返回 404 只有两种原因：文件没就位，或旧部署的 `/etc/caddy/Caddyfile` 还没有 `/plugin/*` 路由——后者从仓库模板补上后执行：

```bash
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

`pack_plugin.py` 在打包前后各校验一次（`exports`/`bundle.patch` 是否真的进了包、解包回读是否与源文件一致），失败即非零退出且不留半成品，所以脚本成功即可发布，不必手工核对包内文件。

发布新版本时覆盖 `pump-kb-mcp-connection.tgz` 与 `SHA256SUMS`，带版本号的文件留着归档。客户端必须重新下载并重装才会升级。`.tgz` 响应带 `Cache-Control: no-cache`，覆盖后不会读到代理或浏览器缓存里的旧包。

## 9. 外部验收

服务器访问自身公网 IP 通常不通（云主机不提供 hairpin NAT），第 6、7 节的 `curl` 只能证明本机内部连通。最终验收需在外部主机执行：

```bash
curl -I https://<服务器 IP>/mcp                  # 未携带令牌，返回 401 属预期
curl --cacert $HOME/.dsh/pki/pump-kb-ca.crt https://<服务器 IP>/healthz
curl --cacert $HOME/.dsh/pki/pump-kb-ca.crt https://<服务器 IP>/plugin/SHA256SUMS
# 最后一条打印两行哈希才算发布成功；404 说明第 8 节还没做或 Caddyfile 缺 /plugin/*

# 或运行仓库的验收脚本，覆盖全部 7 个工具与内联 PNG
PUMP_KB_URL=https://<服务器 IP>/mcp PUMP_KB_TOKEN=<token> \
  SSL_CERT_FILE=$HOME/.dsh/pki/pump-kb-ca.crt python tests/test_http.py
```

最后一行输出 `通过` 即为成功。

## 10. 常见故障对照

| 现象 | 原因 | 处理 |
|---|---|---|
| TLS 握手报 `UNEXPECTED_EOF` | Caddyfile 缺少 `default_sni` | 补上该指令后执行 `systemctl restart caddy` |
| 外部无法连接，服务器内 `curl 127.0.0.1` 正常 | 安全组未放行 443，或本地代理拦截了裸 IP 连接 | 安全组放行 TCP 443；用 `check-host.net` 从外部验证 |
| 服务启动后立即退出 | `data/work` 不存在，且 `ReadWritePaths` 未加 `-` | 补 `-`，或先执行 `mkdir -p data/work` |
| `--check` 报 `FAIL index:bm25 缺失` | 克隆所得不含索引 | 执行 `pipeline.run --stages index --bm25-only`，再 `systemctl restart pump-kb` |
| 请求返回 421 Misdirected Request | 服务绑定 `127.0.0.1` 时 MCP SDK 自动启用 DNS-rebinding 白名单，反代转发的 Host 不在白名单内 | 现版本已关闭该检查；自建复现时设置 `PUMP_KB_ALLOWED_HOSTS=<域名>` |
| 进程被 OOM 终止 | 在 1.7 GB 内存上使用全量档 | 改用轻量档，或将内存扩展至 4 GB 以上 |

## 11. 后续维护

- **更新数据**：上传新的 `books/` 与 `data/index/`，执行 `systemctl restart pump-kb`，客户端无需改动。
- **新增书籍**：在服务器执行 `python -m pipeline.run`，重启服务。`search_book` 的结果与开场白将自动包含新书，插件无需重装。
- **升级代码**：上传代码，执行 `--check`，再执行 `systemctl restart pump-kb`。
- **更换令牌**：修改 `/etc/pumpvalve-kb.env` 并重启服务，客户端在插件配置页重新保存令牌。
- **发布插件包**：按第 8 节重新打包上传；客户端重新下载并重装后生效，服务地址与令牌保留。

## 附录：常用命令

```bash
systemctl status pump-kb caddy
journalctl -u pump-kb -n 50 --no-pager
curl -s http://127.0.0.1:8848/healthz

systemctl restart pump-kb
systemctl reload caddy

sudo -u pumpkb /opt/pumpvalve-kb/.venv/bin/python -m server.pump.server --check
```
