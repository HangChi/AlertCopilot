# Contract: ATT&CK 目录查询与映射规范化（AI 链路增强）

本契约定义 003 的 ATT&CK 目录查询与 `attack_techniques` 规范化逻辑。
**关注点**：消费方（ai_provider / ai_service / 单测）如何获得一致的目录查询与规范化结果。

## 0. 分层校验原则（R-301）

`attack_techniques` 是**宽松可选字段**：任何异常（缺失/空/结构非法/未知 ID）都按
「未映射」降级处理，MUST NOT 导致研判失败。核心字段（disposition/risk_level/
attack_type/summary/evidence/uncertainties/recommendations）仍走 001 的
`validate_triage_result` 严格校验（FR-006），本契约不触碰、不放松。

## 1. 目录查询：by_id / suggest_for（纯函数，R-308）

输入：技术 ID（或场景名）。输出：AttackTechnique（或列表）。查询失败返回 None / 空列表，不抛异常。

### 1.1 by_id(technique_id) -> AttackTechnique | None

| 输入情形 | 行为 |
|---|---|
| `T1110.001`（目录内，已规范化） | 返回该技术完整对象 |
| `t1110`（小写） | 规范化（大写化）后返回 `T1110` |
| `T1110.1`（点号后位数不足） | 规范化补零为 `T1110.001` 后匹配；无法规范化则返回 None |
| `T9999`（不在目录） | 返回 None |
| `""` / 非字符串 | 返回 None（防御式） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 精确命中 | `T1110.001` | dict，`technique_id == "T1110.001"` |
| 大小写漂移 | `t1110` | 返回 `T1110` 技术对象 |
| 格式漂移 | `T1110.1` | 返回 `T1110.001` 技术对象（补零规范化） |
| 未知 ID | `T9999` | None |
| 空/非法输入 | `""` | None |

### 1.2 suggest_for(scenario) -> list[AttackTechnique]

| 输入情形 | 行为 |
|---|---|
| `ssh_bruteforce` | 返回 [T1110, T1110.001]（暴力破解相关） |
| `anomalous_login` | 返回 [T1078, T1078.001]（账号盗用相关） |
| `port_scan` | 返回 [T1046]（网络服务发现/侦察） |
| `normal_login` | 返回 []（良性场景不推荐攻击技术，R-303 / spec Edge Case） |
| `duplicate` | 返回 []（重复告警不单独映射，spec Edge Case） |
| 未知场景 | 返回 [] |

## 2. 规范化：normalize_techniques(raw) -> list[AttackMapping]

输入：模型输出的原始 `attack_techniques`（任意类型）。输出：规范化后的映射列表（合法元素）。

### 2.1 输入-输出行为表

| 输入情形 | 行为 | 结果 |
|---|---|---|
| 字段缺失 / None | 按「未映射」处理 | 返回 [] |
| 空数组 `[]` | 合法（良性场景） | 返回 [] |
| 非数组（dict / str / int） | 整字段按「未映射」处理（R-301） | 返回 [] |
| 数组元素不是 dict | 该条丢弃 | 保留其余 |
| 元素缺 technique_id / tactic / name | 该条丢弃 | 保留其余 |
| technique_id 大小写/格式漂移 | 规范化后匹配目录 | 规范化 ID 保留 |
| technique_id 未知（不在目录） | 过滤该条（R-305） | 保留其余 |
| confidence 非法（非 high/medium/low） | 该条丢弃 | 保留其余 |
| confidence 大小写漂移（如 `HIGH`） | 规范化（小写）后保留 | 保留（`high`） |
| confidence 缺失 | 按 medium 兜底 | 保留（默认 medium） |
| description 缺失 | 从目录补（by_id 命中时） | 保留（补默认说明） |
| 全部元素非法 | 全部丢弃 | 返回 []（界面显示未映射占位） |

### 2.2 规范化的确定性

- `normalize_techniques` 是纯函数：相同输入必得相同输出（可单测，R-303 固定映射的先例）。
- 输出元素字段固定为 `technique_id` / `tactic` / `name` / `confidence` / `description`（FR-301）。
- 目录未命中时 description 由目录补全（`by_id` 命中则用目录 description，否则用模型自带
  或省略），保证与界面展开说明一致（FR-306）。

## 3. 来源与结构一致性（R-303，宪法 III）

- **MockProvider**：按 scenario 固定生成 `attack_techniques`（同结构同字段同值），
  不发网络请求；normal_login / duplicate 返回空数组 + 场景说明由界面按 scenario 补。
- **RealProvider**：模型输出经 `normalize_techniques` 规范化（含未知过滤）。
- 两模式输出**结构完全一致**（界面同渲染代码），仅来源标注不同（模拟研判 vs 真实模型）。

**必须有的行为用例表**：

| 用例 | 输入（mock scenario） | 期望输出 |
|---|---|---|
| ssh_bruteforce | scenario=ssh_bruteforce | `attack_techniques = [T1110(high), T1110.001(high)]` |
| anomalous_login | scenario=anomalous_login | `[T1078(medium), T1078.001(medium)]` |
| port_scan | scenario=port_scan | `[T1046(medium)]` |
| normal_login | scenario=normal_login | `[]`（良性，不硬映射） |
| duplicate | scenario=duplicate | `[]`（不单独映射） |

> 实现注记（2026-12-01）：Mock 的 `raw_log` 缺失路径（`insufficient_evidence`）同样返回
> `attack_techniques = []`——证据不足不硬映射（与 spec Edge Case「不伪装成功」一致）；
> `inject_invalid` 路径**不携带该字段**（校验失败路径不变）。Mock 映射经
> `attack_map.suggest_for` 取目录条目后补 confidence（ssh=high / anomalous_login=medium / port_scan=medium）。

## 4. 消费方约束

- `run_triage` 返回的结果 dict 中：Real 路径 MUST 先 `normalize_techniques` 再存
  `attack_techniques` 字段；Mock 路径 MUST 直接生成合法列表（不经过度规范化）。
- `validate_triage_result`（001 既有）MUST 保持原样：不校验 `attack_techniques`、
  不因该字段异常抛错（宽松校验是独立新增逻辑，R-301 分层）。
- 渲染消费方（app.py）MUST NOT 假设字段存在：`result.get("attack_techniques") or []`
  风格读取（FR-302 兼容旧结果）。
