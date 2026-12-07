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

| 项 | 轻装（BM25） | 全装（+语义检索） |
|---|---|---|
| 内存 | 256 MB 足够 | **≥ 4 GB**（模型常驻 ~2.1 GB） |
| 磁盘 | 镜像 ~300 MB | + 模型 2.2 GB |
| CPU | 1 核 | 2 核 |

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

## 方式 B：systemd + 本机 venv

```bash
cd /opt/pumpvalve-kb
bash scripts/bootstrap.sh light          # 服务器只要轻装
sudo useradd -r -s /usr/sbin/nologin pumpkb
sudo chown -R pumpkb:pumpkb /opt/pumpvalve-kb
echo "PUMP_KB_TOKEN=$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')" | sudo tee /etc/pumpvalve-kb.env
sudo chmod 600 /etc/pumpvalve-kb.env
sudo cp deploy/pump-kb.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now pump-kb
curl -s http://127.0.0.1:8848/healthz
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
| 连接超时 | 安全组没放行 443；或 Caddy 未启动 |
| 首次检索 40 s | 全装首次加载 bge-m3；轻装无此问题 |
| `no book matches scope` | 客户端传了服务端没有的学科标签 |
