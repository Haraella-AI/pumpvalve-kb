# deploy/ —— 服务器侧部署

拓扑是两段式：**MCP 服务在服务器，DSH 在本机**。本机不需要 Python，也不存语料。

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

## 方式 A：Docker（推荐）

```bash
cd /opt/pumpvalve-kb/deploy
cp .env.example .env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # 生成 token 填进 .env
docker compose up -d --build
docker compose ps
curl -s http://127.0.0.1:8848/healthz
```

端口刻意只绑 `127.0.0.1`，公网访问一律走反向代理。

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
docker compose build --build-arg TIER=light
```

内存可降到 512 MB，镜像小 3 GB，代价是语义检索降级为纯词法（召回 93%，`top_k=8` 时 100%）。

## 方式 B：systemd + 本机 venv

```bash
cd /opt/pumpvalve-kb
bash scripts/bootstrap.sh full           # 与镜像同档；模型缓存在 ~/.cache/huggingface
sudo useradd -r -s /usr/sbin/nologin pumpkb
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

Caddy 一行搞定证书：

```bash
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo sed -i "s/{$PUMP_KB_DOMAIN}/pump.example.com/" /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

没有域名也行：`caddy reverse-proxy --from :8443 --to 127.0.0.1:8848`（自签证书，DSH 端需信任）。
内网使用可以省掉 TLS，但 token 会在明文里传，**不建议**。

## 客户端（每台本机）

只装 DSH 插件，不需要 Python：

```yaml
# plugin/cordis.patch.yml
transport: streamable-http
url: 'https://pump.example.com/mcp'
headers:
  Authorization: 'Bearer ${credential:PUMP_KB_TOKEN}'
```

token 存到 DSH 的凭据里（值只填 token 本身，前缀 `Bearer ` 已写在配置中）。

## 自测

```bash
PUMP_KB_URL=https://pump.example.com/mcp PUMP_KB_TOKEN=<token> \
  python tests/test_http.py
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
- [ ] 对外只有 443，证书有效
- [ ] 服务账号无登录 shell、仓库只读
- [ ] 日志不打印 token（当前实现不打印）

## 常见问题

| 现象 | 原因 |
|---|---|
| 401 | `Authorization` 少了 `Bearer ` 前缀，或 token 不一致 |
| 421 Misdirected Request | 设了 `PUMP_KB_ALLOWED_HOSTS` 但没列上反代转发进来的域名；清空即不校验 Host |
| 连接超时 | 安全组没放行 443；或 Caddy 未启动 |
| 首次检索很慢（几分钟） | 在下载 2.2 GB 模型；先按“预热模型”拉一次 |
| 首次检索 40 s | 模型已就绪，仍在加载进内存；之后毫秒级 |
| 容器被 OOM kill | 内存不足 4 GB 却用了全装；换 `TIER=light` 或加内存 |
| `no book matches scope` | 客户端传了服务端没有的学科标签 |
