# Contract: 聚合 / 过滤 / 统计（展示层派生）

本契约定义 002 的展示层派生逻辑：聚合分组、过滤、统计三者的函数契约与判定顺序。
**关注点**：展示层消费方（app.py）如何获得一致的列表与数字。

## 判定顺序（顺序本身是契约）

```text
build_alert_groups(alerts) ──▶ groups + 普通告警
apply_filter(entries, severity_filter) ──▶ 过滤后条目
compute_summary(states, entries) ──▶ {total, high, pending}
```

**必须先聚合、后过滤、再统计**；任何改变该顺序的实现都违反本契约。

## 1. build_alert_groups(alerts) -> (entries, groups, invalid_duplicate_refs)

输入：全部告警列表。
输出三元组：
- `entries`：聚合条目列表（普通告警 dict + 聚合组 `{"master": ..., "duplicate_count": N}`，均为「1 个展示条目」）；
- `groups`：`dict[master_id -> AlertGroup]`，供展开渲染组内重复告警明细；
- `invalid_duplicate_refs`：`duplicate_of` 无效的 alert_id 列表（FR-112 防御式标记）。

| 输入情形 | 行为 |
|---|---|
| alert.scenario == "duplicate" 且 context.duplicate_of 指向有效主告警 | 归入该主告警的组；组不单独出现在输出中 |
| alert.scenario != "duplicate" | 普通展示条目 |
| alert.scenario == "duplicate" 但 duplicate_of 缺失/指向不存在/指向 duplicate 自身 | 防御式：按普通展示条目输出，并在返回结构中标记 `invalid_duplicate_refs`（FR-112） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 主告警无重复 | ALT-004（无任何告警指向） | 普通条目，不产生组 |
| 单重复组 | ALT-001 + ALT-027 | 聚合条目 1 个：master=ALT-001，duplicates=[ALT-027] |
| 多重复组 | ALT-002 + ALT-026 + ALT-030 | 聚合条目 1 个：master=ALT-002，duplicates=[ALT-026, ALT-030] |
| 引用缺失 | 构造 duplicate_of="ALT-999"（不存在） | 该告警按普通条目输出，invalid_duplicate_refs 包含其 alert_id |
| 自引用 | 构造 duplicate_of=自身 alert_id | 同上（防御式） |
| 指向重复 | 构造 duplicate_of 指向另一 duplicate | 同上（防止链式聚合） |
| 全量样本 | 实测 30 条 | 24 展示条目：20 普通 + 4 聚合（ALT-001←1、002←2、003←2、005←1） |

**不变量**：G-1（master 非 duplicate）、G-2（组内 duplicate_of==master）、
G-3（alert_id 单组出现）、G-4（引用无效→普通条目 + 标记）。

## 2. apply_filter(entries, severity_filter) -> list

输入：聚合后的展示条目 + 过滤条件。输出：过滤后条目。

| severity_filter | 行为 |
|---|---|
| `all` | 全部条目通过 |
| `HIGH` / `MEDIUM` / `LOW` | 普通条目按 original_severity 判定；聚合条目按 **master.original_severity** 判定（组内 duplicate 不单独判定，FR-111） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| HIGH | 30 条（HIGH 3 / MEDIUM 17 / LOW 10） | 3 条（实测）；无聚合组主告警为 HIGH 之外混入 |
| MEDIUM | 同上 | 13 条（聚合口径：4 条 MEDIUM duplicate 折叠后不再单独占位）；含主告警 severity=MEDIUM 的聚合组（ALT-001/002） |
| LOW | 同上 | 8 条（聚合口径：2 条 LOW duplicate 折叠）；全部 normal_login 或 LOW duplicate 的主告警判定 |
| 聚合跟随主告警 | 主告警 ALT-001（MEDIUM）+ 组内重复（LOW/MEDIUM 混合） | 选 MEDIUM 时该聚合条目显示，选 LOW 时不显示（组内 LOW 重复不单独拉出） |

> 注：MEDIUM/LOW 过滤数字为**聚合后口径**（MEDIUM 17→13、LOW 10→8），因为 6 条 duplicate
> （MEDIUM 4：ALT-025/028/029/030、LOW 2：ALT-026/027）折叠后不再按自身 severity 单独占位；
> 原始 30 条分布（17/10）仅存在于未聚合基线。顺序契约「先聚合再过滤」保证此口径成立。

## 3. compute_summary(states, entries) -> {total, high, pending}

输入：states、**过滤后** entries。输出：统计 dict。

> 2026-12-02：原签名带未使用的 `alerts` 参数，易被误解为「统计走全量」，已移除。

| 字段 | 口径 |
|---|---|
| total | len(过滤后 entries)（聚合条目计 1，FR-103） |
| high | 过滤后条目中 original_severity==HIGH 数量（聚合条目按 master 判定） |
| pending | 过滤后条目中 states[alert_id]==pending 数量（聚合条目按 master 状态；组内重复不单独计数） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 初始全 pending、filter=all | 30 条、全部 pending | {total:24, high:3, pending:24} |
| 初始全 pending、filter=HIGH | 同上 | {total:3, high:3, pending:3} |
| 一条 SSH 研判完成（review） | states[ALT-001]=review，filter=all | {total:24, pending:23}（ALT-001 所在聚合条目非 pending） |
| 确认后 | states[ALT-001]=confirmed，filter=all | pending 仍 23（确认不改变 pending 口径，只改变 review→confirmed） |

> 注：聚合条目计 1 时，total 初始为 24 而非 30——这是 spec 决策的「过滤后列表条目数」
> 口径；30 条原始基线由界面页脚说明（FR-103）。

## 4. 消费方（app.py）渲染约束

- 列表单选（st.radio）的 options 必须是**过滤后展示条目**的标识；聚合条目显示为
  「主告警名 · master_id · +N 重复」，点击选中即选中主告警（001 单选逻辑复用）。
- 聚合条目展开后展示组内每条重复告警的明细行（alert_id/名称/时间/来源/风险/状态），
  明细行本身不可作为单选 options（避免与主告警选中冲突），但可提供「选中该重复告警」
  入口切换 current_alert_id（FR-110）。
- 展开态由 `expanded_groups`（set[str]）驱动；按钮切换即增删该 set。
