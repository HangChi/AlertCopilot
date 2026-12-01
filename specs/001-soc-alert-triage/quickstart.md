# Quickstart Validation: SOC 告警 AI 智能研判（AlertCopilot MVP）

Phase 1 输出：可执行的端到端验证场景。每条对应 spec 的 Acceptance Scenarios / SC，验证记录表在实现完成前全部标 `⏳`。

## 前置条件

- Python 3.12+，已安装依赖：`pip install -r requirements.txt`
- 模拟数据已生成并入库：`python scripts/generate_alerts.py`（产物 `data/alerts.json`）
- 运行：`streamlit run alertcopilot/app.py`（本机浏览器打开）

## 验证场景

### VS-01 数据加载与列表展示（FR-001 / FR-002 / SC-001）

1. 启动应用，确认顶部标注「模拟数据」。
2. 确认列表展示 ≥ 5 条告警（名称/ID/来源 IP/风险等级/状态）。
3. 逐条点击告警，详情区字段与所选告警一一对应，无串数据。

### VS-02 触发研判与加载态（FR-003 / FR-004 / SC-002）

1. 未选中告警时，「开始 AI 研判」不可用或点击被阻止并提示。
2. 选中告警后点击研判，界面进入加载状态，期间不可重复触发。
3. 整体操作路径（选择 → 详情 → 研判 → 确认）≤ 4 步。

### VS-03 结构化结果分区展示（FR-005 / SC-003）

1. 对一条 `ssh_bruteforce` 告警发起研判，确认成功。
2. 结果按 风险等级 / 行为定性 / 攻击类型 / 结论 / 证据 / 信息缺口 / 建议 分区；证据与推断分离。
3. Mock 模式下确认标注「模拟研判」。

### VS-04 人工确认闭环（FR-007 / SC-004）

1. 对已成功研判的告警点击「确认研判」，状态变为「已确认」。
2. 再次点击确认，状态不变、无错误（幂等）。

### VS-05 失败可感知与重试（FR-006 / FR-008 / SC-004）

1. `AI_PROVIDER=real` 且不设 `LLM_API_KEY` → 触发研判，页面提示配置错误，不展示结果。
2. 网络断开或超时 → 提示失败原因，提供重试入口。
3. 构造非法返回（Mock 注入或代理改包）→ 研判失败提示，可重试，不渲染未校验内容。

### VS-06 差异化场景演示（FR-011 / SC-005）

1. 对 `normal_login` 告警研判 → 结果倾向 benign_likely / LOW。
2. 对缺 `raw_log` 的告警研判 → 结果 insufficient_evidence / UNKNOWN，列出缺口。
3. 与高危告警结果对比，输出差异明显。

### VS-07 数据异常兜底（FR-012）

1. 临时改名 `data/alerts.json` → 启动/加载给出明确错误提示，不白屏。

## 验证记录表

| 场景 | 对应条目 | 结果 | 备注 |
|---|---|---|---|
| VS-01 | FR-001/002, SC-001 | ✅ | 30 条模拟告警，列表/详情字段一一对应（代码层验证） |
| VS-02 | FR-003/004, SC-002 | ✅ | 未选中禁用；状态机 pending→analyzing；操作路径 ≤4 步 |
| VS-03 | FR-005, SC-003 | ✅ | Mock 全场景校验通过；证据与推断分开展示；标注「模拟研判」 |
| VS-04 | FR-007, SC-004 | ✅ | review→confirmed；confirmed 幂等（单测覆盖） |
| VS-05 | FR-006/008, SC-004 | ✅ | 配置缺失 kind=config、非法枚举拒绝（单测覆盖）；网络/超时提示文案就绪 |
| VS-06 | FR-011, SC-005 | ✅ | ssh→suspicious/HIGH·MEDIUM、normal→benign_likely/LOW、缺 raw_log→insufficient_evidence/UNKNOWN |
| VS-07 | FR-012 | ✅ | 损坏/缺失文件抛 AlertDataError，页面提示不白屏 |

> 说明：VS-01~04、06、07 已在代码层与单测层验证通过；VS-05 的配置缺失/非法返回已由单测覆盖，
> 网络/超时由单测（URLError/TimeoutError 分类）覆盖，非法返回注入已由浏览器 e2e 自动化
> （`INJECT_APP_URL` 链路，`MOCK_INJECT_INVALID=1` 注入非法 TriageResult → parse 错误提示 → 不渲染结果 → 可重试）。
> 真实模型接入后（2026-12-01）：VS-02/03/04 已用真实模型 + playwright 浏览器全流程验证通过（8/8 全绿，
> 含加载态、分区结果、无「模拟研判」标注、确认后列表状态同步）；002 界面回归 + 注入链路合计 16/16 全绿。
