"""展示层派生：重复告警聚合、风险等级过滤、统计摘要（data-model §1/§2）。

对外 API：
- build_alert_groups(alerts) -> (entries, groups, invalid_duplicate_refs)   聚合分组（FR-108~112）
- apply_filter(entries, severity_filter) -> list                            风险等级过滤（FR-101/111）
- compute_summary(states, entries) -> dict                                  统计摘要（FR-102/103）

判定顺序契约（contracts/grouping-filter-stats.md）：先聚合 → 再过滤 → 后统计。
全部为纯函数：不修改入参、无 IO、无 session_state 依赖，可独立单测。
"""

from __future__ import annotations

from typing import Final

# 过滤条件（data-model §1.3）
FILTER_ALL: Final = "all"
VALID_FILTERS: Final = (FILTER_ALL, "HIGH", "MEDIUM", "LOW")


class AlertGroup:
    """聚合组：主告警 + 指向它的重复告警（展示层实体，G-1~G-3）。"""

    __slots__ = ("master", "duplicates")

    def __init__(self, master: dict, duplicates: list[dict]) -> None:
        if master["scenario"] == "duplicate":  # G-1
            raise ValueError("主告警不能是重复告警: {}".format(master["alert_id"]))
        self.master = master
        self.duplicates = duplicates


def _duplicate_target(alert: dict) -> str | None:
    """取 duplicate 告警的 duplicate_of 目标；缺失返回 None。"""
    context = alert.get("context") or {}
    target = context.get("duplicate_of")
    return target if isinstance(target, str) and target else None


def build_alert_groups(alerts: list[dict]) -> tuple[list[dict], dict[str, AlertGroup], list[str]]:
    """聚合分组（契约 §1）。

    返回 (entries, groups, invalid_duplicate_refs)：
    - entries：展示条目列表——普通告警为 dict，聚合组为 {"master": <主告警 dict>, "duplicate_count": N}；
      每个元素即「1 个列表条目」（24 = 20 普通 + 4 聚合）。
    - groups：master_id -> AlertGroup（供展开渲染组内重复告警明细）。
    - invalid_duplicate_refs：duplicate_of 无效（缺失/指向不存在/指向 duplicate 自身）的
      alert_id 列表，按普通告警展示（FR-112 防御式）。

    不变量：G-1 主告警非 duplicate；G-2 组内 duplicate_of==master_id；
    G-3 同一 alert_id 只出现在一个组；G-4 无效引用→普通条目 + 标记。
    """
    by_id: dict[str, dict] = {a["alert_id"]: a for a in alerts}
    masters: dict[str, list[dict]] = {}
    invalid: list[str] = []

    for alert in alerts:
        if alert["scenario"] != "duplicate":
            continue
        target = _duplicate_target(alert)
        master = by_id.get(target) if target else None
        # G-4 防御：引用缺失 / 指向不存在 / 指向 duplicate 自身（防链式聚合）
        if master is None or master["scenario"] == "duplicate" or target == alert["alert_id"]:
            invalid.append(alert["alert_id"])
            continue
        masters.setdefault(target, []).append(alert)

    entries: list = []
    groups: dict[str, AlertGroup] = {}
    for alert in alerts:
        if alert["scenario"] == "duplicate" and alert["alert_id"] in invalid:
            entries.append(alert)  # G-4：无效引用按普通告警
            continue
        if alert["scenario"] == "duplicate":
            continue  # 有效重复告警不单独占位
        dup_list = masters.get(alert["alert_id"], [])
        if dup_list:
            groups[alert["alert_id"]] = AlertGroup(master=alert, duplicates=dup_list)
            entries.append(
                {"master": alert, "duplicate_count": len(dup_list)}
            )  # 聚合条目计 1
        else:
            entries.append(alert)  # 普通条目

    return entries, groups, invalid


def _is_group_entry(entry: dict) -> bool:
    """聚合条目判定：含 master 键即聚合条目（普通条目为告警 dict，无此键）。"""
    return "master" in entry


def _entry_severity(entry: dict) -> str:
    """条目风险等级：普通条目按自身，聚合条目按主告警（FR-111）。"""
    if _is_group_entry(entry):
        return entry["master"]["original_severity"]
    return entry["original_severity"]


def apply_filter(entries: list, severity_filter: str) -> list:
    """按风险等级过滤展示条目（契约 §2，FR-101/111）。

    - `all`：全部通过。
    - HIGH/MEDIUM/LOW：普通条目按 original_severity；聚合条目按 master.original_severity
      （组内重复告警不单独参与过滤）。
    非法过滤条件抛 ValueError（合法值见 VALID_FILTERS）。
    """
    if severity_filter not in VALID_FILTERS:
        raise ValueError(
            "非法过滤条件: {}（合法: {}）".format(severity_filter, ", ".join(VALID_FILTERS))
        )
    if severity_filter == FILTER_ALL:
        return list(entries)
    return [e for e in entries if _entry_severity(e) == severity_filter]


def compute_summary(states: dict[str, str], entries: list) -> dict:
    """统计摘要（契约 §3，FR-102/103）。

    口径（data-model S-2~S-4）：
    - total：len(过滤后 entries)——聚合条目计 1；
    - high：过滤后条目中 severity==HIGH 数量（聚合条目按主告警判定）；
    - pending：过滤后条目中 states==pending 数量（聚合条目按主告警状态；组内重复不单独计数）。

    只接收**过滤后**的 entries：统计口径就是「屏幕上看到的条目」，不存在按原始 alerts
    重算的分支。原签名带一个未使用的 `alerts` 参数，容易被误解为「统计走全量」，
    2026-12-02 取消（契约 §1/§3、data-model S-1 同步）。
    """
    total = len(entries)
    high = sum(1 for e in entries if _entry_severity(e) == "HIGH")
    pending = 0
    for e in entries:
        master_id = e["master"]["alert_id"] if _is_group_entry(e) else e["alert_id"]
        if states.get(master_id, "pending") == "pending":
            pending += 1
    return {"total": total, "high": high, "pending": pending}
