# deploy/ —— 服务器侧部署

拓扑是两段式：**MCP 服务在服务器，DSH 在本机**。本机不需要 Python，也不存语料。

> 这里是参考实现（Docker / 域名 / 全装）。**已经真实落地过一次的是"无 Docker + 只有 IP + 轻装"**，
> 逐条命令、期望输出和踩过的坑在同仓的 [服务器部署](../docs/deploy/server-deploy.md)——第一次部署
> 建议直接照那份走，本文当作变体参考。

```
本机 DSH ──HTTPS + Bearer──▶ Caddy(443) ──▶ pump-kb 容器(127.0.0.1:8848)
                                              │
                                              ├─ books/      语料
                                              ├─ compute/    公式与表
                                              └─ data/index/ 检索索引
```

## 服务器要求

默认**全装**（向量 + BM25）。语义检索要常驻 bge-m3，内存是硬门槛。

| 项 | 全装（默认） | 轻装（只需 BM25） |
|---|---|---|
| 内存 | **≥ 4 GB**（模型常驻约 2.1 GB） | 512 MB |
| 磁盘 | 镜像约 1.6 GB + 模型卷 2.2 GB | 镜像约 400 MB |
| CPU | 2 核 | 1 核 |
| 首次检索 | 加载模型约 40 s（不含首次下载） | 无 |

## 当前这台实例

| 项 | 值 |
|---|---|
| 地址 | `https://<服务器 IP>/mcp`（安全组只放行 22 / 443） |
| 机器 | 阿里云 2 核 / 1.7 GB / Ubuntu 26.04 / Python 3.14 |
| 档位 | **轻装（BM25）**——全装要常驻 bge-m3 约 2.1 GB，这台内存不够，会被 OOM kill |
| 进程 | systemd `pump-kb.service`，`127.0.0.1:8848`；Caddy 2.6.2 反代 443 |
| 证书 | Caddy 内部 CA 签的 IP 证书，见 `Caddyfile.ip`；根证书在 `/ca.crt` 上发布，客户端自助取回并核对指纹（见下） |
| token | `/etc/pumpvalve-kb.env`（600，root） |
| 数据 | `data/index/` 是构建产物（`.gitignore` 里），这台是从本机 tar 上去的，没在服务器重建；因此 `kb_version` 带的是那次 tar 时的内容哈希 |

## 方式 A：Docker（推荐）

```bash
cd /opt/pumpvalve-kb/deploy
cp .env.example .env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # 把输出填进 .env 的 PUMP_KB_TOKEN
docker compose up -d --build
docker compose ps
curl -s http://127.0.0.1:8848/healthz
```

`.env.example` 的 token 默认留空。监听 `0.0.0.0` 时若 token 为空、过短或是占位值，进程会直接退出（fail closed），
所以没填 token 的容器起不来是预期行为，不是故障。

端口刻意只绑 `127.0.0.1`，公网访问一律走反向代理。

> **镜像靠 `COPY data/index` 把索引带进去。** 仓库里放了一个 `.gitkeep` 占位，所以空目录也能构建；
> 但真正跑起来仍需要索引（构建产物，`.gitignore` 里），否则 preflight 会报 `index:bm25 缺失` 并退出。
> 先建一次：`python -m pipeline.run --stages index --bm25-only`。

### 预热模型（可选，推荐）

模型 2.2 GB 不打进镜像，第一次检索时才下载到 `pump-kb-models` 卷——不预热的话，
上线后第一个提问的人要等下载 + 加载。提前拉一次：

```bash
docker compose run --rm pump-kb python -c \
  "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-m3'); print('model ready')"
```

下载慢的话，在 `.env` 里加 `HF_ENDPOINT=https://hf-mirror.com`（env_file 会带进容器）。

也可以完全离线：把开发机上的 `data/models/bge-m3/` 整个拷到服务器，按 `docker-compose.yml`
里的注释改成挂载该目录，并在 `.env` 设 `PUMP_KB_MODEL=/models/bge-m3`。

### 只要 BM25 时

```bash
TIER=light docker compose up -d --build
```

内存可降到 512 MB，镜像小 3 GB，代价是语义检索降级为纯词法（召回 93%，`top_k=8` 时 100%）。

## 方式 B：systemd + 本机 venv

```bash
cd /opt/pumpvalve-kb
bash scripts/bootstrap.sh full           # 与镜像同档；索引缺失时会自动建 BM25 索引
                                         # 内存 < 4 GB 的机器换成 light（本仓库这台就是）
sudo useradd -r -s /usr/sbin/nologin pumpkb
mkdir -p data/work                       # 先建目录再 chown，否则目录归 root
sudo chown -R pumpkb:pumpkb /opt/pumpvalve-kb
echo "PUMP_KB_TOKEN=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')" | sudo tee /etc/pumpvalve-kb.env
echo "HF_HOME=/opt/pumpvalve-kb/data/work/hf" | sudo tee -a /etc/pumpvalve-kb.env
sudo chmod 600 /etc/pumpvalve-kb.env
sudo cp deploy/pump-kb.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now pump-kb
curl -s http://127.0.0.1:8848/healthz
```

这一档的模型缓存在 `data/work/hf`（上面写进了 `HF_HOME`）。先预热一次，别让第一个提问的人等下载：

```bash
sudo -u pumpkb env HF_HOME=/opt/pumpvalve-kb/data/work/hf \
  /opt/pumpvalve-kb/.venv/bin/python -c \
  "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-m3'); print('model ready')"
```

## TLS 与域名

**有备案域名**（推荐，客户端零配置）：Caddy 自动申请公网证书。

```bash
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo mkdir -p /var/log/caddy && sudo chown caddy:caddy /var/log/caddy
sudo sed -i 's/{$PUMP_KB_DOMAIN}/pump.example.com/' /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
（`Caddyfile` 里的 `{$PUMP_KB_DOMAIN}` 也可以不改，直接给 Caddy 进程设同名环境变量；
`sed` 用单引号，避免 shell 先把 `{$PUMP_KB_DOMAIN}` 展开成空串。）

**只有 IP**（本仓库现在这台就是这个形态）：用 `deploy/Caddyfile.ip`，Caddy 内部 CA 签一张
IP 证书。客户端必须信任该 CA，否则握手报 `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`：

```bash
sudo cp deploy/Caddyfile.ip /etc/caddy/Caddyfile
sudo sed -i '/^#/!s/203.0.113.10/<服务器 IP>/g' /etc/caddy/Caddyfile   # 只改配置行，注释里的示例值留着
sudo mkdir -p /srv/pump-kb
sudo cp /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt /srv/pump-kb/ca.crt
sudo chmod 644 /srv/pump-kb/ca.crt
sudo systemctl reload caddy
sha256sum /srv/pump-kb/ca.crt        # 这句要公布出去
```

`Caddyfile.ip` 里带了 `/ca.crt`，把根证书发布在同一个站点上，**装插件的人就不需要 SSH**。
`sha256sum` 的这行指纹要发给每个安装者，他们取回证书后比对（这是引导阶段唯一的信任依据，
因为第一次取证书时客户端还没法校验证书本身）。

```bash
# 客户端：curl -k 取回 → 比指纹 → 设 NODE_EXTRA_CA_CERTS，然后重启 DSH
curl -k https://<服务器 IP>/ca.crt -o ~/.dsh/pki/pump-kb-ca.crt
sha256sum ~/.dsh/pki/pump-kb-ca.crt
```

```powershell
# 本机：让 Node（DSH）信任它，然后重启 DSH
[Environment]::SetEnvironmentVariable('NODE_EXTRA_CA_CERTS',
    "$env:USERPROFILE\.dsh\pki\pump-kb-ca.crt", 'User')
```

Caddyfile 里那句 `default_sni` 不是可选项：客户端用 IP 连不会发 SNI，Caddy 会拿网卡地址
（阿里云是内网 IP）去挑证书，永远挑不到，握手直接断。原因写在 `Caddyfile.ip` 的注释里。

内网使用可以省掉 TLS，但 token 会在明文里传，**不建议**。

## 客户端（每台本机）

只装 DSH 插件，不需要 Python。插件包从 `https://<地址>/plugin/pump-kb-mcp-connection.tgz`
下载，在 **插件 → Add plugin** 里粘贴 `.tgz` 的绝对路径安装；**不要选「本地目录」**，
那会生成 `link:` 依赖，源码目录一移动插件就失效。装好后打开「泵阀知识库」的 **配置**：
服务地址、凭据名、连接超时、工具调用超时都是表单字段，保存即重连，不用碰 YAML。

下载的 `.tgz` 放在 `~/.dsh/plugin-packages/` 之类不会被清理的目录并**保留**：profile 的依赖记的是
它的绝对路径，删掉后 DSH 再装或卸任何插件都会报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL`。

三件事要先就位：

1. DSH 凭据里有一条 `PUMP_KB_TOKEN`（值只填 token 本身，`Bearer ` 前缀由插件拼）；
2. 纯 IP 部署要信任 Caddy 的 CA（`NODE_EXTRA_CA_CERTS`，见上一节）；
3. 服务器可达（`https://<地址>/healthz` 返回 ok）。

没有界面时（批量部署、CI）直接写 profile 的 `cordis.patch.yml` 也行，字段与表单一一对应：

```yaml
- insert:
    - id: pump-kb-mcp
      name: '@local/pump-kb-mcp-connection'
      config:
        url: 'https://<服务器 IP>/mcp'
        tokenRef: PUMP_KB_TOKEN
        startupTimeoutMs: 60000
        toolCallTimeoutMs: 180000
```

## 自测

```bash
PUMP_KB_URL=https://<服务器 IP>/mcp PUMP_KB_TOKEN=<token> \
  SSL_CERT_FILE=$HOME/.dsh/pki/pump-kb-ca.crt python tests/test_http.py
```

会先探 `/healthz`，再校验“无 token 必须 401”，最后跑 `calculate` 与 `lookup_table`。

## 更新数据

索引与语料都在镜像里，更新需重建：

```bash
git pull
python -m pipeline.run --stages index --bm25-only   # 只改了切块/表格时
docker compose up -d --build
```

只换书不改代码时，也可以把 `books/`、`data/index/` 做成挂载卷，改完 `docker compose restart`，不必重建镜像。

## 安全清单

- [ ] `PUMP_KB_TOKEN` 是 32 字节随机值，不是 `change-me`
- [ ] 8848 只绑 `127.0.0.1`，安全组未放行
- [ ] 对外只有 443（安全组未放行 8848），证书链与客户端信任已对齐
- [ ] `/plugin/*` 是**公开静态路由**（无令牌）：`/srv/pump-kb/plugin/` 里只放 `.tgz` 与 `SHA256SUMS`，不含任何密钥
- [ ] 服务账号无登录 shell、仓库只读
- [ ] 日志不打印 token（当前实现不打印）

## 常见问题

| 现象 | 原因 |
|---|---|
| 401 | `Authorization` 少了 `Bearer ` 前缀，或 token 不一致 |
| 421 Misdirected Request | 设了 `PUMP_KB_ALLOWED_HOSTS` 但没列上反代转发进来的域名；清空即不校验 Host |
| 装别的插件报 `ERR_PNPM_TARBALL_READ_LOCAL_TARBALL` | 当初安装本插件用的 `.tgz` 被删除或移动；放回原路径，或先卸载本插件再重装 |
| `/plugin/...` 404 | 插件包没发布，或 Caddyfile 缺 `/plugin/*` 路由；见[服务器部署](../docs/deploy/server-deploy.md)第 8 节 |
| 连接超时 | 安全组没放行 443；或 Caddy 未启动 |
| 首次检索很慢（几分钟） | 在下载 2.2 GB 模型；先按“预热模型”拉一次 |
| 首次检索 40 s | 模型已就绪，仍在加载进内存；之后毫秒级 |
| 容器被 OOM kill | 内存不足 4 GB 却用了全装；换 `TIER=light` 或加内存 |
| `no book matches scope` | 客户端传了服务端没有的学科标签 |
