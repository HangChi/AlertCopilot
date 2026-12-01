"""smart_grouping 单测（T401/T402）：启发式聚合行为用例表 + 不变量 + 条目合并。

契约：specs/004-smart-grouping/contracts/smart-grouping-enrichment.md §1 / §0
"""

from __future__ import annotations

import pytest

from alertcopilot.services.alert_service import load_alerts
from alertcopilot.services.grouping import build_alert_groups
from alertcopilot.services.smart_grouping import (
    ATTACK_SCENARIOS,
    build_smart_groups,
    merge_smart_groups,
)

DATA_PATH = "alertcopilot/data/alerts.json"


@pytest.fixture(scope="module")
def alerts() -> list[dict]:
    return load_alerts(DATA_PATH)


def _alert(
    alert_id: str,
    scenario: str,
    source_ip: str,
    event_time: str,
    target_ip: str = "10.0.0.1",
    severity: str = "MEDIUM",
    duplicate_of: str | None = None,
) -> dict:
    context: dict = {}
    if duplicate_of:
        context["duplicate_of"] = duplicate_of
    return {
        "alert_id": alert_id,
        "alert_name": scenario,
        "scenario": scenario,
        "source_ip": source_ip,
        "target_ip": target_ip,
        "event_time": event_time,
        "original_severity": severity,
        "context": context,
    }


def _ids(group: dict) -> tuple[str, list[str]]:
    return group["master"]["alert_id"], [a["alert_id"] for a in group["similar_alerts"]]


# ── T401: build_smart_groups 行为用例表 ──


def test_full_sample_three_groups_and_coverage(alerts):
    """全量样本：3 个智能组；coverage = {grouped: 7, considered: 16}（SC-401/SC-402）。"""
    groups, coverage = build_smart_groups(alerts)
    assert len(groups) == 3
    assert coverage == {"grouped": 7, "considered": 16}

    got = {_ids(g)[0]: _ids(g)[1] for g in groups}
    assert got == {
        "ALT-014": ["ALT-013", "ALT-015"],  # 203.0.113.4 + port_scan（ALT-014 时间最早）
        "ALT-007": ["ALT-010"],  # 203.0.113.17 + anomalous_login
        "ALT-008": ["ALT-011"],  # 203.0.113.38 + anomalous_login
    }


def test_port_scan_group_master_is_earliest(alerts):
    """同源同场景多目标：master 取时间最早（ALT-014 15:40:36 < ALT-013 15:42:36）。

    契约用例表原文写 master=ALT-013（笔误）——按「时间最早」规则实际为 ALT-014，
    已回改契约（见 tasks.md 实现记录）。
    """
    groups, _ = build_smart_groups(alerts)
    port_scan_group = next(
        g for g in groups if g["master"]["source_ip"] == "203.0.113.4"
    )
    assert port_scan_group["master"]["alert_id"] == "ALT-014"
    assert [a["alert_id"] for a in port_scan_group["similar_alerts"]] == ["ALT-013", "ALT-015"]
    assert port_scan_group["group_kind"] == "heuristic"
    assert "同源 IP 203.0.113.4" in port_scan_group["similarity_reason"]
    assert "端口扫描" in port_scan_group["similarity_reason"]
    assert "60 分钟" in port_scan_group["similarity_reason"]


def test_anomalous_login_groups(alerts):
    groups, _ = build_smart_groups(alerts)
    by_master = {g["master"]["alert_id"]: g for g in groups}
    assert [a["alert_id"] for a in by_master["ALT-007"]["similar_alerts"]] == ["ALT-010"]
    assert [a["alert_id"] for a in by_master["ALT-008"]["similar_alerts"]] == ["ALT-011"]
    assert "异常登录" in by_master["ALT-007"]["similarity_reason"]


def test_normal_login_excluded(alerts):
    """良性场景排除：normal_login 8 条不参与（SG-1）。"""
    groups, coverage = build_smart_groups(alerts)
    member_ids = {a["alert_id"] for g in groups for a in g["similar_alerts"]}
    member_ids |= {g["master"]["alert_id"] for g in groups}
    normal_ids = {a["alert_id"] for a in alerts if a["scenario"] == "normal_login"}
    assert not (member_ids & normal_ids)
    assert len(normal_ids) == 8
    # considered 16 = 6 ssh + 5 anomalous + 5 port_scan（不含 8 良性 + 6 重复）
    assert coverage["considered"] == 16


def test_prebuilt_duplicate_not_in_smart_groups(alerts):
    """预埋互斥：duplicate 告警不进入智能组（SG-3 / FR-402）。"""
    groups, _ = build_smart_groups(alerts)
    member_ids = {a["alert_id"] for g in groups for a in g["similar_alerts"]}
    member_ids |= {g["master"]["alert_id"] for g in groups}
    duplicate_ids = {a["alert_id"] for a in alerts if a["scenario"] == "duplicate"}
    assert not (member_ids & duplicate_ids)


def test_window_boundary_not_grouped():
    """时间窗边界：同源同场景差 61 分钟 → 不聚合（窗口 60）。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.77", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.77", "2026-12-01 11:01:00"),
    ]
    groups, coverage = build_smart_groups(alerts)
    assert groups == []
    assert coverage == {"grouped": 0, "considered": 2}


def test_window_boundary_exact_60_grouped():
    """恰好在 60 分钟边界 → 聚合（≤ window_min）。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.77", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.77", "2026-12-01 11:00:00"),
    ]
    groups, coverage = build_smart_groups(alerts)
    assert len(groups) == 1
    assert coverage == {"grouped": 2, "considered": 2}


def test_window_anchored_on_cluster_lead_not_chained():
    """窗口以簇首为基准（非链式）：0/55/115 分钟 → 第三条超窗另起一簇（不成组）。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.77", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.77", "2026-12-01 10:55:00"),
        _alert("X3", "port_scan", "203.0.113.77", "2026-12-01 11:55:00"),
    ]
    groups, _ = build_smart_groups(alerts)
    assert len(groups) == 1
    assert groups[0]["master"]["alert_id"] == "X1"
    assert [a["alert_id"] for a in groups[0]["similar_alerts"]] == ["X2"]


def test_different_scenarios_same_source_not_grouped():
    """不同场景同源 → 不聚合（scenario 维度，SG-2）。"""
    alerts = [
        _alert("X1", "ssh_bruteforce", "203.0.113.88", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.88", "2026-12-01 10:05:00"),
        _alert("X3", "anomalous_login", "203.0.113.88", "2026-12-01 10:10:00"),
    ]
    groups, coverage = build_smart_groups(alerts)
    assert groups == []
    assert coverage == {"grouped": 0, "considered": 3}


def test_different_sources_not_grouped():
    alerts = [
        _alert("X1", "port_scan", "203.0.113.88", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.89", "2026-12-01 10:05:00"),
    ]
    assert build_smart_groups(alerts)[0] == []


def test_single_alert_not_grouped():
    groups, coverage = build_smart_groups([_alert("X1", "port_scan", "203.0.113.88", "2026-12-01 10:00:00")])
    assert groups == []
    assert coverage == {"grouped": 0, "considered": 1}


def test_configurable_window():
    """窗口可配：差 30 分钟的 2 条在 window_min=10 下不聚合，在 60 下聚合。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.88", "2026-12-01 10:00:00"),
        _alert("X2", "port_scan", "203.0.113.88", "2026-12-01 10:30:00"),
    ]
    assert build_smart_groups(alerts, window_min=10)[0] == []
    assert len(build_smart_groups(alerts, window_min=60)[0]) == 1


def test_master_tiebreak_by_severity():
    """master 并列（同一时间）→ 取 original_severity 最高（HIGH 优先）。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.88", "2026-12-01 10:00:00", severity="LOW"),
        _alert("X2", "port_scan", "203.0.113.88", "2026-12-01 10:00:00", severity="HIGH"),
    ]
    groups, _ = build_smart_groups(alerts)
    assert groups[0]["master"]["alert_id"] == "X2"
    assert [a["alert_id"] for a in groups[0]["similar_alerts"]] == ["X1"]


def test_unparseable_time_not_merged():
    """时间不可解析的告警不参与聚合（保守降级，不抛异常）。"""
    alerts = [
        _alert("X1", "port_scan", "203.0.113.88", "not-a-time"),
        _alert("X2", "port_scan", "203.0.113.88", "2026-12-01 10:00:00"),
    ]
    groups, coverage = build_smart_groups(alerts)
    assert groups == []
    assert coverage == {"grouped": 0, "considered": 2}


# ── T402: 不变量（data-model §1.1 SG-1~SG-5）──


def test_invariants_on_full_sample(alerts):
    groups, _ = build_smart_groups(alerts)
    seen: set[str] = set()
    for group in groups:
        master = group["master"]
        assert master["scenario"] in ATTACK_SCENARIOS  # SG-1
        assert group["group_kind"] == "heuristic"  # SG-5
        assert group["similarity_reason"]
        for similar in group["similar_alerts"]:
            assert similar["scenario"] == master["scenario"]  # SG-2
            delta = abs(
                __import__("datetime").datetime.strptime(similar["event_time"], "%Y-%m-%d %H:%M:%S")
                - __import__("datetime").datetime.strptime(master["event_time"], "%Y-%m-%d %H:%M:%S")
            )
            assert delta.total_seconds() <= 60 * 60  # SG-4
        ids = [master["alert_id"]] + [a["alert_id"] for a in group["similar_alerts"]]
        assert not (seen & set(ids))  # SG-3
        seen |= set(ids)


def test_pure_and_deterministic(alerts):
    """纯函数：不修改入参；相同输入两次输出一致（SC-402）。"""
    snapshot = [dict(a) for a in alerts]
    first = build_smart_groups(alerts)
    second = build_smart_groups(alerts)
    assert [a["alert_id"] for a in alerts] == [a["alert_id"] for a in snapshot]
    assert [g["master"]["alert_id"] for g in first[0]] == [g["master"]["alert_id"] for g in second[0]]
    assert first[1] == second[1]


def test_prebuilt_group_master_not_absorbed_by_smart_group():
    """预埋组主告警即便同源同场景也不进智能组（避免双重归属 SG-3）。"""
    alerts = [
        _alert("M1", "port_scan", "203.0.113.90", "2026-12-01 10:00:00"),
        _alert("M2", "port_scan", "203.0.113.90", "2026-12-01 10:05:00"),
        _alert("D1", "duplicate", "203.0.113.90", "2026-12-01 10:06:00", duplicate_of="M1"),
    ]
    groups, coverage = build_smart_groups(alerts)
    assert groups == []
    assert coverage == {"grouped": 0, "considered": 2}


# ── merge_smart_groups：条目合并（契约 §0）──


def test_merge_full_sample_entry_count(alerts):
    """24 预埋口径条目 → 20 条目（7 条被 3 个智能组吸收，组条目占 3 个位置）。"""
    entries, groups, _ = build_alert_groups(alerts)
    smart_groups, _ = build_smart_groups(alerts)
    merged = merge_smart_groups(entries, smart_groups)
    assert len(entries) == 24
    assert len(merged) == 20
    # 4 个预埋组条目保持原样
    assert len([e for e in merged if "master" in e and "group_kind" not in e]) == 4
    # 3 个智能组条目
    assert len([e for e in merged if e.get("group_kind") == "heuristic"]) == 3


def test_merge_smart_entry_structure(alerts):
    """智能组条目：master + similar_alerts + similar_count + reason + group_kind。"""
    entries, _, _ = build_alert_groups(alerts)
    smart_groups, _ = build_smart_groups(alerts)
    merged = merge_smart_groups(entries, smart_groups)
    entry = next(
        e
        for e in merged
        if e.get("group_kind") == "heuristic" and e["master"]["alert_id"] == "ALT-014"
    )
    assert set(entry.keys()) == {
        "master",
        "similar_alerts",
        "similar_count",
        "similarity_reason",
        "group_kind",
    }
    assert entry["similar_count"] == len(entry["similar_alerts"]) == 2


def test_merge_absorbed_members_not_standalone(alerts):
    """被吸收的相似告警不再单独占位，但主告警仍在。"""
    entries, _, _ = build_alert_groups(alerts)
    smart_groups, _ = build_smart_groups(alerts)
    merged = merge_smart_groups(entries, smart_groups)
    flat_ids = set()
    for entry in merged:
        if "master" in entry:
            flat_ids.add(entry["master"]["alert_id"])
            if entry.get("group_kind") == "heuristic":
                flat_ids |= {a["alert_id"] for a in entry["similar_alerts"]}
        else:
            flat_ids.add(entry["alert_id"])
    assert {"ALT-013", "ALT-014", "ALT-015"} <= flat_ids
    standalone = [e["alert_id"] for e in merged if "master" not in e]
    assert not ({"ALT-013", "ALT-015", "ALT-010", "ALT-011"} & set(standalone))
    assert "ALT-014" not in standalone and "ALT-007" not in standalone


def test_merge_without_smart_groups_is_identity(alerts):
    """无智能组时合并为恒等（不改变 002 口径）。"""
    entries, _, _ = build_alert_groups(alerts)
    assert merge_smart_groups(entries, []) == entries


def test_merge_keeps_prebuilt_entries(alerts):
    """预埋组条目原样保留（FR-402 互不干扰）。"""
    entries, _, _ = build_alert_groups(alerts)
    prebuilt = [e for e in entries if "master" in e]
    merged = merge_smart_groups(entries, build_smart_groups(alerts)[0])
    for entry in prebuilt:
        assert entry in merged
