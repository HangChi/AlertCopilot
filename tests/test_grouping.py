"""grouping 单测：聚合分组（T101）+ 过滤（T103）+ 统计（T103）。

覆盖 contracts/grouping-filter-stats.md §1/§2/§3 行为用例表与不变量 G-1~G-4、
data-model S-1~S-4。实测基准数字：30 条 → 24 展示条目（20 普通 + 4 聚合）；
HIGH 3 / MEDIUM 17 / LOW 10。
"""

from __future__ import annotations

import pytest

from alertcopilot.services.alert_service import PENDING, load_alerts
from alertcopilot.services.grouping import (
    AlertGroup,
    VALID_FILTERS,
    apply_filter,
    build_alert_groups,
    compute_summary,
)

DATA_PATH = "alertcopilot/data/alerts.json"


@pytest.fixture()
def alerts():
    return load_alerts(DATA_PATH)


# ── T101: build_alert_groups 分组正确性（契约 §1）──


def test_full_sample_entries_count(alerts):
    """全量样本：24 展示条目 = 20 普通 + 4 聚合（实测）。"""
    entries, groups, invalid = build_alert_groups(alerts)
    assert len(entries) == 24
    assert len(groups) == 4
    assert invalid == []  # 数据预埋 6/6 引用全部有效


def test_full_sample_group_members(alerts):
    """4 个聚合组：ALT-001←1 / 002←2 / 003←2 / 005←1。"""
    entries, groups, invalid = build_alert_groups(alerts)
    assert set(groups.keys()) == {"ALT-001", "ALT-002", "ALT-003", "ALT-005"}
    assert [d["alert_id"] for d in groups["ALT-001"].duplicates] == ["ALT-027"]
    assert [d["alert_id"] for d in groups["ALT-002"].duplicates] == ["ALT-026", "ALT-030"]
    assert {d["alert_id"] for d in groups["ALT-003"].duplicates} == {"ALT-028", "ALT-029"}
    assert [d["alert_id"] for d in groups["ALT-005"].duplicates] == ["ALT-025"]


def test_master_without_duplicates_no_group(alerts):
    """主告警无重复（ALT-004 等）不产生组，按普通条目展示。"""
    entries, groups, _ = build_alert_groups(alerts)
    assert "ALT-004" not in groups
    entry_ids = [e["alert_id"] for e in entries if "master" not in e]
    assert "ALT-004" in entry_ids


def test_duplicates_not_in_entries():
    """有效重复告警不单独占位（G-3 派生）：entries 中不出现 ALT-025~030。"""
    entries, _, _ = build_alert_groups(load_alerts(DATA_PATH))
    entry_ids = []
    for e in entries:
        if "master" in e:
            entry_ids.append(e["master"]["alert_id"])
        else:
            entry_ids.append(e["alert_id"])
    assert not {"ALT-025", "ALT-026", "ALT-027", "ALT-028", "ALT-029", "ALT-030"} & set(entry_ids)


def test_aggregate_entry_shape():
    """聚合条目结构：{"master": dict, "duplicate_count": N}。"""
    entries, _, _ = build_alert_groups(load_alerts(DATA_PATH))
    agg = [e for e in entries if "master" in e]
    assert len(agg) == 4
    assert all(e["duplicate_count"] >= 1 for e in agg)
    assert all(e["master"]["scenario"] != "duplicate" for e in agg)  # G-1


# ── T101: 防御式处理（FR-112 / G-4 / 契约 §1）──


def _mk_alert(alert_id, duplicate_of=None, scenario="duplicate"):
    """构造一条最小合法告警（可指定 duplicate_of 以注入缺陷）。"""
    return {
        "alert_id": alert_id,
        "alert_name": "构造告警",
        "event_time": "2026-12-01 00:00:00",
        "source_ip": "203.0.113.99",
        "target_ip": "10.0.0.99",
        "rule_name": "test-rule",
        "original_severity": "LOW",
        "raw_log": "test log",
        "scenario": scenario,
        "context": {"duplicate_of": duplicate_of} if duplicate_of else {},
    }


def test_invalid_ref_missing():
    """duplicate_of 缺失 → 按普通条目 + invalid_duplicate_refs 标记。"""
    entries, groups, invalid = build_alert_groups([_mk_alert("ALT-100", None)])
    assert len(groups) == 0
    assert invalid == ["ALT-100"]
    assert any(e["alert_id"] == "ALT-100" and "master" not in e for e in entries)


def test_invalid_ref_nonexistent():
    """duplicate_of 指向不存在 → 普通条目 + 标记（契约用例）。"""
    entries, groups, invalid = build_alert_groups(
        [_mk_alert("ALT-100", "ALT-999"), _mk_alert("ALT-001", scenario="ssh_bruteforce")]
    )
    assert "ALT-999" not in groups
    assert invalid == ["ALT-100"]
    assert any(e["alert_id"] == "ALT-100" for e in entries)


def test_invalid_ref_self():
    """自引用 → 普通条目 + 标记（契约用例）。"""
    entries, groups, invalid = build_alert_groups([_mk_alert("ALT-100", "ALT-100")])
    assert len(groups) == 0
    assert invalid == ["ALT-100"]


def test_invalid_ref_points_to_duplicate():
    """指向另一 duplicate → 该条按普通条目 + 标记（防链式聚合，契约用例）。
    ALT-101 指向主告警 ALT-102 是有效引用，应正常聚合；仅 ALT-100（指向 duplicate）无效。"""
    alerts = [
        _mk_alert("ALT-100", "ALT-101"),
        _mk_alert("ALT-101", "ALT-102"),
        _mk_alert("ALT-102", scenario="ssh_bruteforce"),
    ]
    entries, groups, invalid = build_alert_groups(alerts)
    assert set(groups.keys()) == {"ALT-102"}
    assert invalid == ["ALT-100"]
    assert {d["alert_id"] for d in groups["ALT-102"].duplicates} == {"ALT-101"}
    # 展示条目：ALT-100 普通 + ALT-102 聚合条目
    assert len(entries) == 2


def test_invalid_ref_scenario_not_duplicate():
    """非 duplicate 场景即使有 duplicate_of 也按普通条目。"""
    alert = _mk_alert("ALT-100", "ALT-001", scenario="normal_login")
    entries, groups, invalid = build_alert_groups([alert, _mk_alert("ALT-001", scenario="ssh_bruteforce")])
    assert len(groups) == 0  # normal_login 不聚合
    assert invalid == []
    assert any(e["alert_id"] == "ALT-100" for e in entries)


# ── T103: apply_filter（契约 §2）──


@pytest.fixture()
def built(alerts):
    entries, groups, invalid = build_alert_groups(alerts)
    return entries, groups, invalid


def test_filter_all_passes(built):
    entries, _, _ = built
    assert apply_filter(entries, "all") == list(entries)


@pytest.mark.parametrize(
    "filt,expected_count",
    [("HIGH", 3), ("MEDIUM", 13), ("LOW", 8)],
)
def test_filter_counts(alerts, built, filt, expected_count):
    """过滤后条目数（聚合口径）：MEDIUM 17→13、LOW 10→8——6 条 duplicate
    （MEDIUM 4 + LOW 2）折叠后不再按自身 severity 单独占位。"""
    entries, _, _ = built
    filtered = apply_filter(entries, filt)
    assert len(filtered) == expected_count


def test_filter_high_only_high(alerts, built):
    """HIGH 过滤结果全部为 HIGH（含聚合条目按主告警判定）。"""
    filtered = apply_filter(built[0], "HIGH")
    for e in filtered:
        severity = e["master"]["original_severity"] if "master" in e else e["original_severity"]
        assert severity == "HIGH"


def test_filter_group_follows_master(built):
    """聚合跟随主告警：ALT-001（MEDIUM）在 MEDIUM 下显示、LOW 下不显示（FR-111）。"""
    entries, _, _ = built
    medium = apply_filter(entries, "MEDIUM")
    low = apply_filter(entries, "LOW")
    assert any("master" in e and e["master"]["alert_id"] == "ALT-001" for e in medium)
    assert not any("master" in e and e["master"]["alert_id"] == "ALT-001" for e in low)
    # 组内 LOW 重复不单独拉出
    assert not any("master" in e and e["master"]["alert_id"] == "ALT-002" for e in low)


def test_filter_invalid_value(built):
    with pytest.raises(ValueError):
        apply_filter(built[0], "CRITICAL")
    with pytest.raises(ValueError):
        apply_filter(built[0], "")


def test_filter_returns_new_list(built):
    """返回新列表不修改原 entries（纯函数）。"""
    entries, _, _ = built
    result = apply_filter(entries, "HIGH")
    assert result is not entries
    assert len(entries) == 24  # 原列表不受影响


# ── T103: compute_summary（契约 §3 / data-model S-1~S-4）──


def test_summary_initial_all(alerts, built):
    """初始全 pending、filter=all：{total:24, high:3, pending:24}（实测口径）。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    assert compute_summary(alerts, states, apply_filter(entries, "all")) == {
        "total": 24,
        "high": 3,
        "pending": 24,
    }


def test_summary_initial_high(alerts, built):
    """初始全 pending、filter=HIGH：{total:3, high:3, pending:3}。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    assert compute_summary(alerts, states, apply_filter(entries, "HIGH")) == {
        "total": 3,
        "high": 3,
        "pending": 3,
    }


def test_summary_after_triage(alerts, built):
    """一条 SSH 研判完成（ALT-001→review）：total 不变、pending 减 1（聚合条目非 pending）。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    states["ALT-001"] = "review"
    summary = compute_summary(alerts, states, apply_filter(entries, "all"))
    assert summary["total"] == 24
    assert summary["pending"] == 23


def test_summary_after_confirm(alerts, built):
    """确认后（ALT-001→confirmed）：pending 口径不变（23），total/high 不变。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    states["ALT-001"] = "confirmed"
    summary = compute_summary(alerts, states, apply_filter(entries, "all"))
    assert summary == {"total": 24, "high": 3, "pending": 23}


def test_summary_duplicate_not_counted(alerts, built):
    """组内重复告警不单独计数：ALT-027 完成研判不影响 pending（聚合条目按主告警状态）。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    states["ALT-027"] = "review"  # 组内重复告警单独 review
    summary = compute_summary(alerts, states, apply_filter(entries, "all"))
    assert summary["pending"] == 24  # 主告警 ALT-001 仍 pending


def test_summary_master_state_counts(alerts, built):
    """聚合条目 pending 按主告警状态：ALT-001 review 而 ALT-027 pending → pending 23。"""
    entries, _, _ = built
    states = {a["alert_id"]: PENDING for a in alerts}
    states["ALT-001"] = "review"
    summary = compute_summary(alerts, states, apply_filter(entries, "all"))
    assert summary["pending"] == 23
