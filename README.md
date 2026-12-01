# AlertCopilot — AI 安全告警智能研判助手

面向 SOC 分析师的告警初步研判辅助工具（MVP Demo）。核心闭环：

**告警选择 → 详情查看 → AI 研判 → 人工确认**

AI 输出结构化、可逐项复核的结果（风险等级 / 行为定性 / 攻击类型 / 证据 / 信息缺口 / 建议），
人保留最终决策权——产品定位是「AI 辅助研判 + 人工确认」，AI 不替代人。

> ⚠️ 本项目所有告警均为**模拟数据**（`scripts/generate_alerts.py` 生成），仅用于演示与验证，
> 不代表真实环境告警分布或准确率。

## 快速开始

前置：Python 3.12+。

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. （可选）重新生成模拟告警数据
python scripts/generate_alerts.py      # 产物：alertcopilot/data/alerts.json

# 3. 启动
streamlit run alertcopilot/app.py
```

浏览器打开 http://localhost:8501 即可使用。

## 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 前端/运行时 | Streamlit 1.36+ | 单页交互应用，session_state 维护状态 |
| 数据 | 本地 `alertcopilot/data/alerts.json` | 30 条模拟告警，脚本生成入库 |
| AI 适配层 | 标准库 `urllib` | OpenAI 兼容 `/chat/completions`，**不引入 SDK** |
| 测试 | pytest | 96 个用例（42 基线 + 002 新增 38 + 配置容错 4 + 注入 4 + AppTest 冒烟 8），覆盖数据/状态机/校验器/聚合/导出/历史 |

## 002 增强能力（筛选 / 统计 / 导出 / 历史 / 聚合）

在 001 核心闭环之上，002 增量交付展示层增强（不改状态机、不改数据、零新增依赖）：

| 能力 | 说明 |
|---|---|
| **风险等级筛选** | 列表顶部按 全部/HIGH/MEDIUM/LOW 过滤；过滤不改变告警数据与状态 |
| **顶部统计概览** | 告警总数 / 高风险 / 待研判三数字，随筛选与研判/确认实时联动；口径 = 过滤后列表条目数（聚合条目计 1），页脚说明原始 30 条基线 |
| **导出 JSON / Markdown** | review / confirmed 状态告警可下载 `{alert_id}-triage.json|md`（浏览器端生成，零写盘），内容与界面同字段同值 |
| **会话内研判历史** | 研判成功自动追加快照（ID/名称/定性/风险/确认状态）；点击条目回跳详情，零状态迁移 |
| **重复告警聚合** | 6 条 duplicate 折叠到主告警之下（ALT-001←1 / 002←2 / 003←2 / 005←1），列表 24 展示条目 = 20 普通 + 4 聚合；展开可见组内明细并可单独研判；展开态 rerun 持久 |

> 统计口径说明：6 条 duplicate（MEDIUM 4 + LOW 2）折叠后不再按自身 severity 单独占位，
> 因此过滤数字为聚合后口径——HIGH→3 / MEDIUM→13 / LOW→8（原始 30 条分布 17/10 仅存在于未聚合基线）。

## 运行模式

通过环境变量 `AI_PROVIDER` 切换（见 `.env.example`）：

| 模式 | 行为 |
|---|---|
| `mock`（默认，未设置时） | 不发起网络请求，按场景规则生成差异化结果；界面标注「模拟研判」 |
| `real` | 调用真实模型，需配置 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` |

真实模式失败（配置缺失 / 网络 / 超时 / 返回不合法）时，页面给出分类错误提示并提供重试入口，
**绝不伪装成研判成功**（FR-008）。

## 数据说明

- 来源：`scripts/generate_alerts.py` 生成，固定随机种子（42），可复现。
- 30 条告警，五类场景分布：ssh_bruteforce 6 / anomalous_login 5 / port_scan 5 /
  normal_login 8 / duplicate 6。
- IP 使用保留地址 `203.0.113.x` 与模拟内网 `10.x`，不含真实环境信息。
- 重新生成：修改脚本后重跑，`data/alerts.json` 会覆盖更新。

## 研判输出结构（TriageResult）

| 字段 | 取值 |
|---|---|
| disposition | suspicious / benign_likely / insufficient_evidence |
| risk_level | HIGH / MEDIUM / LOW / UNKNOWN |
| attack_type | 攻击类型（未知用「未知」） |
| summary | 结论摘要 |
| evidence | 直接证据列表（只放输入中实际存在的信息） |
| uncertainties | 信息缺口 / 推断（与证据分离） |
| recommendations | 处置建议（以核查、观察、人工审批为主） |

所有字段在渲染前经严格校验（枚举 + 类型 + alert_id 匹配），校验失败按研判失败处理（FR-006）。

## 告警处理状态机

```
待研判 pending ──start_triage──▶ 分析中 analyzing ──triage_success──▶ 待人工确认 review
      ▲                              │                                      │
      │                              └──triage_failed──▶ 分析失败 failed    │
      │                                    │  ▲                           │
      └──────────start_triage──────────────┘  │                            ▼
                                          （重试）                       已确认 confirmed（幂等）
```

## 测试

```bash
python -m pytest -q
# 96 passed（含 AppTest 交互冒烟 8 项）
```

### 浏览器端 e2e（playwright，可选）

覆盖 VS-02/03/04 真实模型链路 + 002 界面回归 + VS-05 场景 3 非法返回注入（18 + 可选追加断言）：
真实模型徽标 / 加载态 / 分区结果 / 无模拟标注 / 确认闭环 / 列表同步 / 顶部统计三数字 / 聚合徽标 /
筛选器选项 ≥4 / 聚合展开→明细→查看→折叠闭环（VS-105 场景 2/3 浏览器自动化补齐）；
可选 MOCK 链路追加「模拟研判」标注断言；可选 INJECT 链路追加
「非法返回 → parse 错误提示 → 不渲染结果 → 可重试」三项断言（VS-05 场景 3 自动化）。

前置：应用运行中且 `AI_PROVIDER=real`、`.env` 已配置真实模型密钥、本机已装 playwright 运行环境。

```bash
NODE_PATH=$HOME/.workbuddy/binaries/node/workspace/node_modules \
PLAYWRIGHT_BROWSERS_PATH=$HOME/Library/Caches/ms-playwright \
node scripts/e2e/triage_e2e.cjs
# 18/18 全绿（SUMMARY 全 ✓：含 002 聚合展开/明细/查看/折叠 6 项新断言）

# 可选：追加 mock 模式「模拟研判」标注断言（指向另一个 mock 实例）
MOCK_APP_URL=http://127.0.0.1:8603 \
node scripts/e2e/triage_e2e.cjs
# 19/19 全绿

# 可选：追加 VS-05 场景 3 非法返回注入断言（指向 MOCK_INJECT_INVALID=1 的 mock 实例）
# 启动：AI_PROVIDER=mock MOCK_INJECT_INVALID=1 streamlit run alertcopilot/app.py --server.port 8604
MOCK_APP_URL=http://127.0.0.1:8603 INJECT_APP_URL=http://127.0.0.1:8604 \
node scripts/e2e/triage_e2e.cjs
# 22/22 全绿
```

端口与浏览器路径可通过环境变量 `APP_URL` / `MOCK_APP_URL` / `INJECT_APP_URL` / `CHROME_EXEC` 覆盖；未设置 `CHROME_EXEC` 时脚本会自动从 ms-playwright 缓存探测 chrome-headless-shell，详见脚本头部注释。

## 目录结构

```
alertcopilot/
├── app.py                    # Streamlit 主应用（筛选/列表/详情/研判/确认/导出/历史；聚合结果跨 rerun 缓存）
├── services/
│   ├── alert_service.py      # 数据加载校验 + 五态状态机
│   ├── ai_provider.py        # AIProvider 抽象 + RealProvider + MockProvider + 校验器 + 非法注入钩子（VS-05）
│   ├── ai_service.py         # Prompt 组装 + run_triage 编排
│   ├── grouping.py           # 聚合/过滤/统计纯函数（build_alert_groups/apply_filter/compute_summary）
│   ├── exports.py            # 导出纯函数（build_export_json / build_export_markdown，零写盘）
│   └── history.py            # 研判历史快照纯函数（record_history_entry / set_history_confirmed）
├── prompts/
│   └── triage_prompt.txt     # 研判 System Prompt（PRD 5.5 模板）
└── data/
    └── alerts.json           # 模拟告警（生成产物）
scripts/generate_alerts.py    # 数据生成脚本
scripts/e2e/triage_e2e.cjs    # playwright 端到端验证（18 主链路 + MOCK/INJECT 可选追加）
tests/                        # pytest 用例（96 个：基线 42 + 002 新增 38 + 容错 4 + 注入 4 + AppTest 冒烟 8）
specs/001-soc-alert-triage/   # 001 特性文档（spec/plan/research/data-model/contracts/quickstart/tasks/checklists）
specs/002-enhancements/       # 002 特性文档（spec/plan/tasks/quickstart + 001 修订对照）
docs/AlertCopilot_PRD.docx    # 项目必需文档（PRD 原始需求）
docs/DEPLOYMENT.md            # 部署与多用户指南（systemd/Nginx/会话隔离/演进路径）
.streamlit/config.toml        # Streamlit 基础配置（回环绑定/反代适配）
```

## 文档导航

本项目采用 GitHub Spec Kit 规范开发，**特性文档**（spec/plan/tasks 等）按工作流约定存放在 `specs/`，**项目必需文档**（PRD 等）存放在 `docs/`：

| 文档 | 内容 | 适用读者 |
|---|---|---|
| `specs/001-soc-alert-triage/spec.md` | 功能规格：5 用户故事、12 功能需求（FR）、6 验收标准（SC）、8 项边界情况 | 需求/评审 |
| `specs/001-soc-alert-triage/plan.md` | 技术方案 + 宪法合规检查 + 实现/验证状态 | 开发/架构 |
| `specs/001-soc-alert-triage/research.md` | 8 项技术决策（R-01~R-08）及备选方案取舍 | 开发/架构 |
| `specs/001-soc-alert-triage/data-model.md` | 实体字段、校验不变量、五态状态机、偏差清单 | 开发 |
| `specs/001-soc-alert-triage/contracts/alerts-data.md` | `alerts.json` 数据契约与样本分布 | 开发 |
| `specs/001-soc-alert-triage/contracts/ai-provider.md` | AI 适配层接口 + TriageResult Schema + Mock 差异化规则 | 开发 |
| `specs/001-soc-alert-triage/tasks.md` | 22 个实现任务 + 完成状态追溯表 | 项目管理 |
| `specs/001-soc-alert-triage/quickstart.md` | VS-01~VS-07 端到端验证场景与验证记录 | 验收/演示 |
| `specs/001-soc-alert-triage/checklists/requirements.md` | 规格质量自检清单 | 需求/评审 |
| `specs/002-enhancements/spec.md` | 002 功能规格：5 能力（筛选/统计/导出/历史/聚合）+ 12 新 FR + 6 SC | 需求/评审 |
| `specs/002-enhancements/plan.md` | 002 技术方案：纯函数分层 + 展示级聚合 + 零新增依赖 + 宪法修订 | 开发/架构 |
| `specs/002-enhancements/tasks.md` | 002 任务清单：5 Phase / 20 任务 + 完成状态追溯表 | 项目管理 |
| `specs/002-enhancements/quickstart.md` | VS-101~VS-106 端到端验证场景与验证记录 | 验收/演示 |
| `docs/AlertCopilot_PRD.docx` | PRD 原始需求输入 | 需求 |
| `docs/DEPLOYMENT.md` | 部署与多用户指南：局域网/systemd/Nginx 反代/会话隔离/演进路径 | 运维/部署 |

另见 `docs/AlertCopilot_PRD.docx`（PRD 原始需求输入）。

## 开发过程说明

- **开发模式**：GitHub Spec Kit（specify → plan → tasks → implement 四阶段，每阶段一次提交）。
- **AI 编程工具使用记录**：本项目由 WorkBuddy（CodeBuddy）智能体在人类监督下实现——
  规划（spec/plan/tasks）与代码实现（services / app / tests）均由 AI 辅助完成，
  人类负责需求定义（PRD）、关键决策确认（技术栈 / 数据契约 / 002 范围）与最终验收。
- **实际投入时间**：共约 6 小时，按 PRD 11.2 拆分如下：
  - 需求与方案确认：约 40 分钟（范围锁定、PRD 基线、001 spec/plan/tasks 文档）
  - 模拟数据准备：约 20 分钟（字段设计、`generate_alerts.py` 生成与校验）
  - 核心产品开发：约 240 分钟（001 闭环开发约 150 分钟 + 002 筛选/统计/导出/历史/聚合接线约 90 分钟）
  - 测试与优化：约 45 分钟（pytest 96 用例、playwright e2e、真实模型链路验证、关键 bug 修复）
  - 整理交付说明：约 15 分钟（README、验证记录表、文档核对回改）
  > 注：001 文档 + 实现约 4 小时，002 增量约 2 小时；上表为按活动类别的大致归并。
- **未完成项**：
  1. VS-05 场景 3「非法返回注入」的浏览器端自动化已补齐（`INJECT_APP_URL` 链路，单测 + e2e 双覆盖）；
     002 聚合展开链路已补齐浏览器端 e2e（展开→明细→查看→折叠 6 项断言，本文件 §测试），
     AppTest 冒烟（`tests/test_app_smoke.py`）与浏览器 e2e 双覆盖。
  2. 部署/多用户场景已落地指南与基础配置（`docs/DEPLOYMENT.md` + `.streamlit/config.toml`）：
     会话级多用户隔离开箱即用；账号体系/跨会话共享历史为演进路径（§5.3），MVP 不涉及。
- **已知缺陷修复**（2026-12-01 e2e 捕获）：告警列表 radio 的 option label 曾依赖动态 `states` 并含富文本
  （`**`/`<span>`），研判/确认后 states 变化导致 widget 被识别为新组件 → DOM 选中态丢失、
  后续 rerun 把完整富文本 label 污染为 option value → 确认后详情区丢失当前告警。
  已修复：radio label 静态化（稳定标识「告警名 · ID」），状态行独立渲染在列表上方（`tests/test_app_smoke.py` 同步断言）。
  教训：**Streamlit widget 的 `format_func` 返回内容必须稳定且为纯文本**，动态状态/富文本应渲染在 widget 之外。
- **真实模型接入**（2026-12-01 已验证）：配置 `.env` 中 `AI_PROVIDER=real` + `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`
  即可切换真实研判（OpenAI 兼容 `/chat/completions`，`response_format=json_object`）。
  已实测 ssh_bruteforce → suspicious/HIGH·MEDIUM、normal_login → benign_likely/LOW、
  anomalous_login/port_scan → suspicious/MEDIUM，证据/缺口/建议分区丰富；
  配置缺失/网络失败/返回非法时界面分类提示（FR-008），无密钥时自动回落 mock 并标注「模拟研判」。
