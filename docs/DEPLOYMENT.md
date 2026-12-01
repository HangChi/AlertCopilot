# AlertCopilot 部署与多用户指南

> 本文档面向「把本地单机 MVP 跑成多人可访问的演示/准生产环境」。
> 核心结论：本项目是 **Streamlit 单页应用 + 本地 JSON 数据 + session_state** 的架构，
> 天然支持浏览器会话级多用户隔离（每个浏览器会话独立 `session_state`，互不串扰）；
> 但**数据/历史/结果目前是进程内会话级**，多用户共享同一份 `alerts.json`（只读演示数据），
> 不涉及写库。若需跨会话持久化（共享研判历史、账号体系），见文末「演进路径」。

---

## 1. 部署形态总览

| 形态 | 适用场景 | 说明 |
|---|---|---|
| 本地单机（现状） | 开发/单人演示 | `streamlit run alertcopilot/app.py` |
| 局域网共享 | 团队演示 | `--server.address 0.0.0.0`，同网段浏览器直连 |
| systemd + Nginx 反代 | 常驻服务器 | 开机自启 + 80/443 端口 + 反代 WebSocket |
| Docker（可选演进） | 环境隔离 | 见 §6，非必需 |

**多用户行为**（所有形态一致）：
- Streamlit 为每个浏览器会话（`session_id`）维护独立 `session_state`——筛选条件、
  展开态、研判历史、确认状态**互不影响**（T-008 起即按会话隔离）。
- 无登录体系：谁拿到 URL 即可用（演示场景可接受）。需要账号控制见 §5。

---

## 2. 环境变量与密钥管理

所有配置通过环境变量注入（`.env` 由应用启动时轻量加载，仅填充未设置键）：

| 变量 | 必填 | 说明 |
|---|---|---|
| `AI_PROVIDER` | 否 | `real`（真实模型）/ `mock`（默认）。**生产建议必须显式设置**，避免误用 mock 冒充真实研判 |
| `LLM_API_KEY` | real 模式必填 | OpenAI 兼容接口密钥 |
| `LLM_BASE_URL` | 否 | 默认 `https://api.openai.com/v1` |
| `LLM_MODEL` | 否 | 默认交由供应商 |
| `LLM_TIMEOUT_SECONDS` | 否 | 默认 30；非法值自动回落，不崩溃（2026-12-01 加固） |
| `MOCK_INJECT_INVALID` | 否 | 验证专用（VS-05 场景 3），生产环境保持 `0`/不设置 |

**密钥管理铁律**：
1. `.env` 已被 `.gitignore` 排除（`!.env.example` 例外），**任何密钥不得写入 `.env.example` 或提交仓库**。
2. 生产环境优先用进程级环境变量 / systemd `EnvironmentFile`（见 §4），避免 `.env` 落在可被读取的目录。
3. 换供应商 = 改 `LLM_BASE_URL` + `LLM_MODEL` + `LLM_API_KEY`，业务代码零改动（适配层不锁供应商）。

> **配置缺失的降级行为（2026-12-02 起）**：`AI_PROVIDER=real` 但缺 `LLM_API_KEY` 时，应用**不会崩**，
> 而是自动**降级为 Mock**，并在页面顶部提示「真实模型配置不可用（原因），已自动降级为模拟研判」，
> 右上角模式胶囊同步显示「模拟研判」。
>
> 好处是演示不中断；代价是**配置错误不会让服务起不来**。因此上线验收必须看页面胶囊，
> 不能只看 `systemctl status` 是 active（见 §7 第 2 项）。

---

## 3. 局域网共享（快速团队演示）

```bash
# 绑定所有网卡，同网段浏览器通过 http://<服务器IP>:8501 访问
streamlit run alertcopilot/app.py \
  --server.address 0.0.0.0 \
  --server.port 8501 \
  --server.headless true
```

> ⚠️ 安全提示：`0.0.0.0` 暴露在局域网，**不应直接暴露公网**。
> 公网访问必须走 Nginx 反代 + 至少基础鉴权（见 §4/§5）。

---

## 4. systemd + Nginx 常驻部署（推荐）

### 4.1 目录与 Python 环境

```bash
sudo mkdir -p /opt/alertcopilot
# 将项目（不含 .git/.workbuddy）拷贝到 /opt/alertcopilot
sudo python3 -m venv /opt/alertcopilot/.venv
sudo /opt/alertcopilot/.venv/bin/pip install -r /opt/alertcopilot/requirements.txt
```

### 4.2 systemd 单元

`/etc/systemd/system/alertcopilot.service`：

```ini
[Unit]
Description=AlertCopilot Streamlit app
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=alertcopilot
Group=alertcopilot
WorkingDirectory=/opt/alertcopilot
EnvironmentFile=/etc/alertcopilot/app.env
# 以 python -m 启动以正确注入项目根到 sys.path（同 001 实测结论）
ExecStart=/opt/alertcopilot/.venv/bin/python -m streamlit run alertcopilot/app.py \
    --server.address 127.0.0.1 \
    --server.port 8501 \
    --server.headless true
Restart=on-failure
RestartSec=5
# 硬性安全加固（可选）：只读文件系统 + 隐藏进程信息
NoNewPrivileges=true
ProtectSystem=full
ReadOnlyDirectories=/opt/alertcopilot

[Install]
WantedBy=multi-user.target
```

密钥文件 `/etc/alertcopilot/app.env`（权限 `600`，仅 root 可读）：

```bash
AI_PROVIDER=real
LLM_API_KEY=<真实密钥>
LLM_BASE_URL=https://<供应商>/v1
LLM_MODEL=<模型>
LLM_TIMEOUT_SECONDS=30
```

> ⚠️ **注意**：`ReadOnlyDirectories` 会让应用无法写入自身目录——本应用只读 `alerts.json`、
> 导出零写盘（`st.download_button` 浏览器端生成），**不写任何落盘文件**，因此该加固安全。
> 若后续增加本地落盘功能需移除该行。

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now alertcopilot
sudo systemctl status alertcopilot --no-pager
```

### 4.3 Nginx 反向代理

Streamlit 是 **WebSocket 长连接** SPA，Nginx 必须正确配置 `Upgrade` 头与长超时：

`/etc/nginx/sites-available/alertcopilot`：

```nginx
server {
    listen 80;
    server_name alert.example.com;

    # 基础鉴权（可选，见 §5）：location 外或此处配置
    location / {
        proxy_pass http://127.0.0.1:8501;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
        proxy_buffering off;   # 关闭缓冲，保证 SSE/WebSocket 实时性
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/alertcopilot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

**故障排查**：
- 页面一直转圈/白屏 → 大概率 WebSocket 未代理成功：检查 `Connection: upgrade` 头与 `proxy_read_timeout`。
- 502 → 确认 `127.0.0.1:8501` 可达（`curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8501`）。
- 与 JobTrace 项目的经验一致：**先改消费方连接、验证、再收监听绑定**；此处 Streamlit 只绑 `127.0.0.1`，由 Nginx 对外，无此风险。

---

## 5. 多用户 / 访问控制

### 5.1 现状能力（会话级隔离，已内置）

- 每个浏览器会话独立 `session_state`：`severity_filter` / `expanded_groups` / `triage_history` /
  告警状态互不影响（002 data-model §4 会话键）。
- 同时在线多人研判**不需要任何额外配置**。

### 5.2 演示场景的最小访问控制（Nginx Basic Auth）

```bash
sudo apt install apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd analyst   # 交互设置密码
```

Nginx `location /` 内追加：

```nginx
auth_basic "AlertCopilot 演示访问";
auth_basic_user_file /etc/nginx/.htpasswd;
```

### 5.3 演进路径（需开发，不在 MVP 范围）

| 需求 | 方案 |
|---|---|
| 账号/角色（analyst/admin） | 引入 Streamlit Authenticator 或自研登录；`session_state.user` 承载角色 |
| 研判历史跨会话共享 | 本地 SQLite 或托管数据库替代 `triage_history` 会话键 |
| 告警数据动态化 | `alerts.json` 只读 → 数据 API / 数据库轮询 |
| 审计日志 | 确认动作落库（目前确认仅改内存状态） |

> 以上演进均不改变核心架构（适配层/校验器/状态机不变），符合「AI 辅助 + 人工确认」宪法约束。

---

## 6. 可选：Docker 化

非必需，但便于环境隔离与 CI：

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "alertcopilot/app.py", \
     "--server.address", "0.0.0.0", "--server.port", "8501", "--server.headless", "true"]
```

> 与 §4.3 相同：容器内绑 `0.0.0.0` 只应暴露给反代，不要直接映射公网端口。

---

## 7. 验证清单（部署后）

1. `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8501` → `200`。
2. 浏览器打开，顶部模式标注与 `AI_PROVIDER` 一致（real 显示「真实模型研判」）。
   若显示「已自动降级为模拟研判」→ 说明 Key/BaseURL 未生效，**必须修好再验收**（服务本身是 active 的）。
3. 两个浏览器（隐身/不同设备）同时操作：筛选、展开、研判互不影响 → 会话隔离生效。
4. 触发一次研判：真实模型延迟约 10s（2026-12-01 实测），确认加载态与结果渲染正常。
5. （可选）重启 systemd 单元：`sudo systemctl restart alertcopilot`，确认自启与数据加载正常。
6. （可选）确认只读加固生效：`sudo systemctl show alertcopilot -p ReadOnlyPaths`，
   且应用运行期间 `find /opt/alertcopilot -newer /opt/alertcopilot/app.py -type f` 无新增落盘文件。

---

## 8. 已知边界（与 README 一致）

- 数据为 30 条固定模拟告警，**只读共享**；多用户不写数据、不共享研判历史（会话级）。
- 配置缺失会**降级为 Mock**（界面有提示），因此健康检查要看「模式胶囊」而非仅看进程存活。
- 无内置账号体系；公网部署必须叠加反代鉴权。
- 单进程部署即可支撑演示规模；如需水平扩展，Streamlit 多实例 + Nginx 负载均衡（会话亲和性 cookie `streamlit_server`）为演进方向。
