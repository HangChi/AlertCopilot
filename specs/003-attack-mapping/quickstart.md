# Quickstart Validation: AlertCopilot 003 MITRE ATT&CK 技术映射

Phase 1 输出：可执行的端到端验证场景。每条对应 spec 的 Acceptance Scenarios / SC。
验证记录表在实现完成前全部标 `⏳`。

## 前置条件

- 001 + 002 已交付：`pip install -r requirements.txt` + `python scripts/generate_alerts.py`
  + `streamlit run alertcopilot/app.py`（003 不改变启动方式）
- 实测基线：30 条告警，5 类场景（ssh_bruteforce 6 / anomalous_login 5 / port_scan 5 /
  normal_login 8 / duplicate 6）；Mock 模式无真实 API 即可演示映射（FR-304）
- 映射锚点（SC-301）：ssh_bruteforce→`T1110`/`T1110.001`、anomalous_login→`T1078`/`T1078.001`、
  port_scan→`T1046`、normal_login→空数组（良性）、duplicate→空数组（不单独映射）

## 验证场景

### VS-301 研判结果展示 ATT&CK 映射（FR-306 / FR-307 / US1 / SC-306）

1. Mock 模式启动，对任一 ssh_bruteforce 告警完成研判（review 状态）。
2. 结果区「攻击类型：SSH 暴力破解」旁出现映射卡片：`T1110` / `T1110.001` 徽章 +
   Credential Access 战术 + Brute Force 名称 + 置信度 high。
3. 点击技术 ID → 展开显示中文说明与官方参考链接（attack.mitre.org）。
4. 对 normal_login 告警研判 → 显示「良性行为，不映射攻击技术」说明，不渲染空卡片。
5. 对 duplicate 告警研判 → 显示「重复告警不单独映射技术」说明。

### VS-302 Mock 模式映射与真实模式结构一致（FR-304 / FR-305 / US2 / SC-301）

1. `AI_PROVIDER=mock` 启动，界面标注「模拟研判」。
2. 依次对 5 类场景各研判 1 条：映射卡片分别显示
   `T1110`+`T1110.001` / `T1078`+`T1078.001` / `T1046` / 良性说明 / 重复告警说明。
3. 每张卡片字段完整（ID / 战术 / 名称 / 置信度），结构与其他卡片一致。
4. 全程无网络请求（Mock 离线可演示）。

### VS-303 宽松校验不阻断研判（FR-302 / SC-302）

1. 构造 `attack_techniques` 为缺失 / 空数组 / 非数组 / 元素缺字段 / 未知 ID 的结果
   （通过单测注入），断言全部按「未映射」处理、研判不抛 AIValidationError。
2. 界面：对含未知 ID 的部分映射结果，有效条目正常展示，未知条目被过滤。
3. 核心字段校验不受影响：非法 disposition 仍研判失败（回归 FR-006）。

### VS-304 导出与历史携带映射（FR-308 / SC-304）

1. 对含映射的 review 告警：导出 JSON，`attack_techniques` 字段完整且与界面同字段同值。
2. 导出 Markdown：含「ATT&CK 技术映射」分区，逐项列出技术明细。
3. 研判含映射告警后查看历史：条目快照含 `attack_techniques`。
4. 对无映射告警（normal_login）：导出不报错；MD 分区显示占位说明。
5. 旧结果（无字段）兼容：构造无该字段的历史/导出输入，不崩溃（单测断言）。

### VS-305 目录查询正确（FR-309 / SC-303）

1. `by_id("T1110.001")` 返回对应技术；`by_id("T9999")` 返回 None；`by_id("")` 返回 None。
2. `suggest_for("ssh_bruteforce")` 返回 ≥1 条；`suggest_for("normal_login")` 返回空列表。
3. 查询全程无异常抛出（纯函数，R-308）。

### VS-306 回归基线（SC-305）

1. `python -m pytest -q`：001 的 42 + 002 的 38 全部通过，新增用例后总量 ≥96。
2. 既有 playwright e2e 断言保持通过（映射卡片不破坏既有 DOM 断言）。
3. `streamlit run app.py` 启动无异常，映射展示不改变操作路径步数（SC-306）。

## 验证记录表

| 场景 | 对应条目 | 结果 | 备注 |
|---|---|---|---|
| VS-301 | FR-306/307, SC-306 | ✅ | Mock 实例截图确认：T1110/T1110.001 徽章 + Credential Access + 置信度「高」+ 技术说明展开（中文说明 + attack.mitre.org 链接）；ALT-017 显示「良性行为，不映射攻击技术」；e2e `mock attack mapping ssh` / `mock benign placeholder` 断言通过 |
| VS-302 | FR-304/305, SC-301 | ✅ | Mock 5 场景固定映射单测全绿（`test_mock_attack_techniques_per_scenario`）；真实模型实测 ALT-003 输出 `T1110.001` / Credential Access / high，与 mock 结构一致（prompt 已补映射指令，见 tasks.md T320） |
| VS-303 | FR-302, SC-302 | ✅ | 缺失/空数组/非数组/元素缺字段/未知 ID/非法 confidence 全部降级为未映射、不抛 AIValidationError（`tests/test_attack_map.py` 63 项 + `test_real_provider_*`）；非法 disposition 仍失败（回归断言） |
| VS-304 | FR-308, SC-304 | ✅ | 导出 JSON 含字段且同值 / MD 新增「ATT&CK 技术映射」分区与占位；历史快照携带字段（AppTest `test_history_snapshot_keeps_attack_techniques`）；旧结果无字段不报错 |
| VS-305 | FR-309, SC-303 | ✅ | `by_id("T1110.001")` 命中、`by_id("T9999")`/`by_id("")` 返回 None、`suggest_for("ssh_bruteforce")` 返 2 条、`suggest_for("normal_login")` 返回 []，全程无异常 |
| VS-306 | SC-305 | ✅ | `pytest` 184 passed（≥96）；e2e 19/19 主链路全绿（含 `attack map section rendered`）、+MOCK 链路 22/22；`streamlit run` 启动无异常，映射为单步展开不增深路径 |

> 回填日期：2026-12-01。验证命令与说明见 `README.md` §测试。
