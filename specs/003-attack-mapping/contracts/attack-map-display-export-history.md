# Contract: ATT&CK 映射展示 / 导出 / 历史（消费方）

本契约定义 003 的 ATT&CK 映射在界面展示、导出、历史快照中的呈现契约。
**关注点**：消费方（app.py / exports.py / history.py）如何一致地呈现与携带映射字段。

## 1. 界面展示（FR-306 / FR-307）

结果区在「攻击类型」旁展示 ATT&CK 映射卡片。**映射信息与攻击类型并列**，供分析师核对
模型判断是否符合安全知识体系（US1）。

### 1.1 有映射时（非空列表）

| 元素 | 呈现 | 交互 |
|---|---|---|
| 技术 ID 徽章 | `T1110.001` 代码样式徽章 | 点击展开技术说明（st.expander，R-306） |
| 战术阶段 | 如 `Credential Access` | 文本 |
| 技术名称 | 如 `Brute Force` | 文本 |
| 置信度 | high/medium/low | 徽章或文本 |
| 技术说明 | 目录 description（中文） | 展开后可见 + 官方链接 |

### 1.2 未映射时（空列表 / 字段缺失，FR-307）

- 显示「未匹配到已知 ATT&CK 技术」占位说明，**不渲染空卡片**。
- 良性场景（normal_login）显示「良性行为，不映射攻击技术」专用说明（spec Edge Case 决策）。
- duplicate 场景显示「重复告警不单独映射技术」说明。

### 1.3 渲染约束

- 映射卡片 MUST 从 `result.get("attack_techniques") or []` 读取（兼容旧结果，FR-302）。
- 操作路径不增深：查看技术说明 = 展开式单步（SC-306）；不引入新页面/弹窗。
- 未映射状态不改变研判结果其余字段的渲染（宽松校验，FR-302）。

## 2. 导出（FR-308）

### 2.1 build_export_json(result) -> str

- 内容 = TriageResult 全字段（含 `attack_techniques`，若存在）；无此字段的旧结果导出
  不报错、不补默认值（R-307 兼容）。
- 导出字段值与界面展示**同字段同值**（002 契约延续）。

### 2.2 build_export_markdown(result) -> str

- 分区呈现：在既有 8 字段分区基础上，新增「ATT&CK 技术映射」分区：
  - 有映射：每条技术 ID / 战术 / 名称 / 置信度 / 说明逐项列出；
  - 无映射：标注「未匹配到已知 ATT&CK 技术」。
- 既有字段分区（alert_id/disposition/risk_level/attack_type/summary/evidence/
  uncertainties/recommendations）保持原样（向后兼容 002 导出格式）。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| JSON 含映射 | result 含 attack_techniques（2 条） | `json.loads` 成功，`attack_techniques` 数组 2 条完整 |
| JSON 无映射（旧结果） | result 无该字段 | 导出成功，无该字段（不报错） |
| MD 含映射 | result 含映射 | 文本含「ATT&CK 技术映射」分区与每条技术明细 |
| MD 无映射 | result 无该字段 | 分区显示「未匹配到已知 ATT&CK 技术」占位 |

## 3. 历史快照（FR-308）

### 3.1 record_history_entry 变更

快照字段新增 `attack_techniques`（可选）：从结果 dict 原样复制（若存在），
不存在则以空数组记录（`[]`）——历史条目的映射信息是研判时刻的只读快照（H-1 追加式不变）。

### 3.2 消费约束

- 历史面板条目可展示映射摘要（如首个技术 ID）或不展示（由 UI 决定），
  但**历史数据本身 MUST 携带** `attack_techniques`（FR-308）。
- 历史点击回跳后，结果区渲染逻辑复用 §1（MUST NOT 新增渲染分支之外的路径）。
- 旧会话历史（无 `attack_techniques` 字段）渲染不报错，按未映射处理（R-307 兼容）。

## 4. 消费方（app.py）渲染约束汇总

| 场景 | 行为 |
|---|---|
| 结果区 + 有映射 | 渲染映射卡片（ID 徽章 + 战术 + 名称 + 置信度 + 可展开说明） |
| 结果区 + 无映射（normal_login） | 良性占位说明 |
| 结果区 + 无映射（duplicate） | 重复告警占位说明 |
| 结果区 + 无映射（其他） | 通用未匹配占位说明 |
| 导出 + 有映射 | JSON/MD 均含字段或分区 |
| 导出 + 无映射 | 不报错；JSON 缺字段 / MD 占位说明 |
| 历史 + 有映射 | 快照携带字段 |
| 历史 + 无字段 | 按未映射兼容渲染 |
