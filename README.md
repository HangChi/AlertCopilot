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
| 测试 | pytest | 41 个用例，覆盖数据/状态机/校验器/差异化 |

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
# 41 passed
```

## 目录结构

```
alertcopilot/
├── app.py                    # Streamlit 主应用（列表/详情/研判/确认）
├── services/
│   ├── alert_service.py      # 数据加载校验 + 五态状态机
│   ├── ai_provider.py        # AIProvider 抽象 + RealProvider + MockProvider + 校验器
│   └── ai_service.py         # Prompt 组装 + run_triage 编排
├── prompts/
│   └── triage_prompt.txt     # 研判 System Prompt（PRD 5.5 模板）
└── data/
    └── alerts.json           # 模拟告警（生成产物）
scripts/generate_alerts.py    # 数据生成脚本
tests/                        # pytest 用例（42 个）
specs/001-soc-alert-triage/   # Spec Kit 文档（spec/plan/tasks/contracts/quickstart）
```

## 开发过程说明

- **开发模式**：GitHub Spec Kit（specify → plan → tasks → implement 四阶段，每阶段一次提交）。
- **AI 编程工具使用记录**：本项目由 WorkBuddy（CodeBuddy）智能体在人类监督下实现——
  规划（spec/plan/tasks）与代码实现（services / app / tests）均由 AI 辅助完成，
  人类负责需求定义（PRD）、关键决策确认（技术栈 / 数据契约）与最终验收。
- **实际投入时间**：约 4 小时（文档阶段 + 实现阶段）。
- **未完成项**：
  1. 浏览器端 e2e 验证（VS-05 场景 3 非法返回注入）未自动化，需手动演示；正常链路已通过 playwright 全流程验证。
  2. 部署/多用户场景未涉及（MVP 为本地单机演示）。
- **真实模型接入**（2026-12-01 已验证）：配置 `.env` 中 `AI_PROVIDER=real` + `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`
  即可切换真实研判（OpenAI 兼容 `/chat/completions`，`response_format=json_object`）。
  已实测 ssh_bruteforce → suspicious/HIGH·MEDIUM、normal_login → benign_likely/LOW、
  anomalous_login/port_scan → suspicious/MEDIUM，证据/缺口/建议分区丰富；
  配置缺失/网络失败/返回非法时界面分类提示（FR-008），无密钥时自动回落 mock 并标注「模拟研判」。
