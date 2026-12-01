"""启发式相似度聚合：按 (source_ip, scenario) + 时间窗动态识别相似告警（004 / R-401 / R-402）。

对外 API：
- ATTACK_SCENARIOS                参与聚合的攻击类场景（良性/重复场景排除，SG-1）
- SCENARIO_LABELS                 场景中文名（生成 similarity_reason）
- build_smart_groups(alerts, window_min=60) -> (smart_groups, coverage)
- merge_smart_groups(entries, smart_groups) -> list   预埋组条目 + 智能组条目 + 普通条目合并

约束：
- 纯函数（确定性、无 IO、无 session_state 依赖），可独立单测（FR-403 / SC-402）
- 与 002 预埋聚合**独立构建、互不干扰**：有 `duplicate_of` 标记的告警不参与（SG-3 / FR-402）
- 智能组为展示层派生：MUST NOT 修改 alerts / 状态机 / 研判结果（data-model §5）
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final

# 参与启发式聚合的攻击类场景（matching 001 样本分布；良性/重复场景排除）
ATTACK_SCENARIOS: Final = ("ssh_bruteforce", "anomalous_login", "port_scan")

SCENARIO_LABELS: Final[dict[str, str]] = {
    "ssh_bruteforce": "SSH 暴力破解",
    "anomalous_login": "异常登录",
    "port_scan": "端口扫描",
}

# master 并列（同一时间）时的严重度优先级（数值小者优先）
SEVERITY_ORDER: Final[dict[str, int]] = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "UNKNOWN": 3}

DEFAULT_WINDOW_MIN: Final = 60
_TIME_FORMAT: Final = "%Y-%m-%d %H:%M:%S"


def _parse_time(alert: dict) -> datetime | None:
    """解析 event_time；缺失/格式非法返回 None（该条不参与时间窗判定，不抛异常）。"""
    raw = alert.get("event_time")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.strptime(raw.strip(), _TIME_FORMAT)
    except ValueError:
        return None


def _has_duplicate_mark(alert: dict) -> bool:
    """是否带预埋重复标记（duplicate 场景或 context.duplicate_of）——预埋组专属（FR-402）。"""
    if alert.get("scenario") == "duplicate":
        return True
    context = alert.get("context") or {}
    target = context.get("duplicate_of")
    return isinstance(target, str) and bool(target)


def _reserved_master_ids(alerts: list[dict]) -> set[str]:
    """预埋组主告警 ID：被 duplicate 指向的告警已被预埋组收编，不再进智能组（SG-3 互斥）。"""
    reserved: set[str] = set()
    for alert in alerts:
        if alert.get("scenario") != "duplicate":
            continue
        target = (alert.get("context") or {}).get("duplicate_of")
        if isinstance(target, str) and target:
            reserved.add(target)
    return reserved


def _cluster_by_window(
    items: list[tuple[datetime, dict]], window_min: int
) -> list[list[tuple[datetime, dict]]]:
    """把同 (source_ip, scenario) 的告警按时间窗切簇：与簇首（最早）差 ≤ window_min 归入同簇。"""
    clusters: list[list[tuple[datetime, dict]]] = []
    current: list[tuple[datetime, dict]] = []
    for stamp, alert in items:
        if not current:
            current = [(stamp, alert)]
            continue
        if stamp - current[0][0] <= timedelta(minutes=window_min):
            current.append((stamp, alert))
        else:
            clusters.append(current)
            current = [(stamp, alert)]
    if current:
        clusters.append(current)
    return clusters


def build_smart_groups(
    alerts: list[dict], window_min: int = DEFAULT_WINDOW_MIN
) -> tuple[list[dict], dict]:
    """启发式聚合（契约 smart-grouping-enrichment.md §1）。

    返回 (smart_groups, coverage)：
    - smart_groups：`[{master, similar_alerts, similarity_reason, group_kind}]`，
      master 为时间最早（并列取严重度最高），similar_alerts 为组内其余（按时间序）；
    - coverage：`{"grouped": 被聚合进组的告警数, "considered": 参与计算的攻击类告警数}`。

    considered = 攻击类场景且无预埋重复标记的告警数（含被预埋组收编的主告警）；
    单条成簇不成组（需 ≥2 条），不误聚良性场景（SG-1）。
    """
    reserved = _reserved_master_ids(alerts)

    considered = 0
    buckets: dict[tuple[str, str], list[tuple[datetime, dict]]] = {}
    sort_index: dict[str, int] = {}

    for idx, alert in enumerate(alerts):
        scenario = alert.get("scenario")
        if scenario not in ATTACK_SCENARIOS:
            continue
        if _has_duplicate_mark(alert):
            continue
        considered += 1
        sort_index[alert["alert_id"]] = idx
        if alert["alert_id"] in reserved:
            continue  # 已被预埋组收编，避免双重归属（SG-3）
        stamp = _parse_time(alert)
        if stamp is None:
            continue  # 时间不可解析：不参与聚合（保守，不合并）
        key = (str(alert.get("source_ip") or ""), scenario)
        buckets.setdefault(key, []).append((stamp, alert))

    smart_groups: list[dict] = []
    for (source_ip, scenario), items in buckets.items():
        items.sort(key=lambda pair: (pair[0], SEVERITY_ORDER.get(pair[1].get("original_severity"), 9)))
        for cluster in _cluster_by_window(items, window_min):
            if len(cluster) < 2:
                continue  # 单条不构成相似组
            master = cluster[0][1]
            similar = [alert for _, alert in cluster[1:]]
            smart_groups.append(
                {
                    "master": master,
                    "similar_alerts": similar,
                    "similarity_reason": "同源 IP {}，{} 分钟内，{}".format(
                        source_ip, window_min, SCENARIO_LABELS.get(scenario, scenario)
                    ),
                    "group_kind": "heuristic",
                }
            )

    # 稳定输出顺序：按 master 在 alerts 中的出现顺序
    smart_groups.sort(key=lambda group: sort_index.get(group["master"]["alert_id"], 0))
    grouped = sum(len(group["similar_alerts"]) + 1 for group in smart_groups)
    return smart_groups, {"grouped": grouped, "considered": considered}


def merge_smart_groups(entries: list, smart_groups: list[dict]) -> list:
    """合并展示条目：预埋组条目 + 智能组条目 + 普通条目（契约 §0 判定顺序）。

    entries 为 `build_alert_groups` 产物（普通告警 dict / 预埋组条目 {"master", "duplicate_count"}）。
    - 预埋组条目原样保留（FR-402 互不干扰）；
    - 智能组 master 所在位置替换为智能组条目（含 similar_alerts / similar_count / group_kind）；
    - 智能组 similar 成员不单独占位（被吸收进组条目）。
    智能组条目同样含 `master` 键，故 002 的 apply_filter / compute_summary 可直接复用。
    """
    group_by_master = {group["master"]["alert_id"]: group for group in smart_groups}
    absorbed = {
        alert["alert_id"]
        for group in smart_groups
        for alert in group["similar_alerts"]
    }

    merged: list = []
    for entry in entries:
        if "master" in entry:  # 预埋组条目
            merged.append(entry)
            continue
        alert_id = entry["alert_id"]
        group = group_by_master.get(alert_id)
        if group is not None:
            merged.append(
                {
                    "master": group["master"],
                    "similar_alerts": group["similar_alerts"],
                    "similar_count": len(group["similar_alerts"]),
                    "similarity_reason": group["similarity_reason"],
                    "group_kind": "heuristic",
                }
            )
        elif alert_id in absorbed:
            continue  # 已被智能组吸收
        else:
            merged.append(entry)
    return merged
