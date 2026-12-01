# Quickstart Validation: AlertCopilot 002 P1 增强 + 重复告警聚合压缩

Phase 1 输出：可执行的端到端验证场景。每条对应 spec 的 Acceptance Scenarios / SC。
验证记录表在实现完成前全部标 `⏳`。

## 前置条件

- 001 已交付：`pip install -r requirements.txt` + `python scripts/generate_alerts.py`
  + `streamlit run alertcopilot/app.py`（002 不改变启动方式）
- 实测基线：30 条告警（HIGH 3 / MEDIUM 17 / LOW 10），6 条 duplicate 指向
  ALT-001←1 / ALT-002←2 / ALT-003←2 / ALT-005←1
  - 过滤数字为**聚合后口径**：MEDIUM→13、LOW→8（6 条 duplicate：MEDIUM 4 + LOW 2
    折叠后不再按自身 severity 单独占位）；原始 17/10 仅存在于未聚合基线

## 验证场景

### VS-101 按风险等级筛选（FR-101 / FR-102 / SC-101）

1. 启动应用，列表默认显示「全部」（24 展示条目）。
2. 切换过滤条件为 HIGH → 列表仅 3 条（聚合条目按其主告警判定）。
3. 切换为 LOW → 列表 8 条（聚合后口径）；切回「全部」→ 恢复 24 展示条目。

### VS-102 顶部统计联动（FR-102 / FR-103 / SC-102）

1. 初始（全部 pending）：统计显示 告警总数 24（过滤后条目）/ 高风险 3 / 待研判 24；
   页脚说明原始 30 条基线。
2. 对一条告警完成研判（pending→review）：待研判数减 1，总数不变。
3. 过滤 HIGH 后：总数 3、高风险 3、待研判随状态联动。

### VS-103 导出 JSON / Markdown（FR-104 / FR-105 / SC-103）

1. 对一条 review 状态告警：点击「导出 JSON」，下载文件可解析，8 字段与界面一致。
2. 点击「导出 Markdown」，文件含全部字段分区。
3. 对 pending 状态告警：无导出入口（或禁用）。
4. 对 confirmed 告警：仍可导出。

### VS-104 会话内研判历史（FR-106 / FR-107 / SC-104）

1. 依次研判告警 A、B → 历史面板出现两条记录（ID/名称/定性/风险/确认状态）。
2. 确认 A → 历史中 A 的确认状态同步为「已确认」。
3. 点击历史条目 A → 详情/结果切换为 A，状态机零迁移（单测断言 states 不变）。
4. 清空会话（刷新）→ 历史为空，显示空状态提示。

### VS-105 重复告警聚合压缩（FR-108 / FR-109 / FR-110 / SC-105）

1. 列表显示 24 展示条目：20 普通 + 4 聚合（ALT-001/002/003/005），聚合条目含「+N 重复」。
2. 展开 ALT-002 聚合组 → 见 ALT-026、ALT-030 两条明细（名称/时间/来源/风险/状态）。
3. 点击明细中 ALT-030 → 详情区切换为该重复告警，可正常研判（复用 001 能力）。
4. 过滤 HIGH 时聚合条目跟随主告警；展开态在 rerun 后保持。

### VS-106 回归基线（SC-106）

1. `python -m pytest -q`：001 的 42 例 + 002 新增全部通过（总量 ≥50）。
2. 既有 playwright e2e 8 项断言保持通过（聚合/统计不破坏既有 DOM 断言）。

## 验证记录表

| 场景 | 对应条目 | 结果 | 备注 |
|---|---|---|---|
| VS-101 | FR-101, SC-101 | ✅ | 全部→24 / HIGH→3 / MEDIUM→13 / LOW→8（聚合后口径）；AppTest + 真实浏览器验证 |
| VS-102 | FR-102/103, SC-102 | ✅ | 初始 24/3/24；研判 ALT-002 后待研判 13→12；页脚 30 条基线说明 |
| VS-103 | FR-104/105, SC-103 | ✅ | review/confirmed 均有 JSON+MD 下载按钮（文件名 ALT-xxx-triage.json\|md）；确认后仍可导出；pending 无入口 |
| VS-104 | FR-106/107, SC-104 | ✅ | 研判 A、B → 历史两条；确认 A → confirmed 同步；点击历史零状态迁移（AppTest 断言 states 不变） |
| VS-105 | FR-108/109/110, SC-105 | ✅ | 24 展示条目（20 普通 + 4 聚合）；展开 ALT-002 见 ALT-026/030 明细；查看 ALT-030 详情切换成功；展开态 rerun 持久 |
| VS-106 | SC-106 | ✅ | pytest 96 passed（42 基线 + 24 grouping + 14 exports/history + 8 AppTest 冒烟 + 4 容错 + 4 注入，总量 ≥50）；e2e 16 项断言全绿（8 既有 + 4 追加 + mock/inject 可选链路） |

> 全部场景在 002 实现完成后已验证通过（2026-12-01，AppTest 交互冒烟 + playwright 真实浏览器 e2e）。
