"""alert_service 单测：数据加载校验（T009）+ 状态机流转（T015）。"""

from __future__ import annotations

import json

import pytest

from alertcopilot.services.alert_service import (
    ANALYZING,
    CONFIRMED,
    FAILED,
    PENDING,
    REVIEW,
    AlertDataError,
    load_alerts,
    new_state_map,
    transition,
)

DATA_PATH = "alertcopilot/data/alerts.json"

# ── T009: load_alerts ──


def test_load_alerts_ok():
    alerts = load_alerts(DATA_PATH)
    assert len(alerts) >= 5  # FR-001
    ids = [a["alert_id"] for a in alerts]
    assert len(ids) == len(set(ids))  # I-1 唯一性


def test_load_alerts_missing_file(tmp_path):
    with pytest.raises(AlertDataError):
        load_alerts(tmp_path / "nope.json")


def test_load_alerts_corrupt_json(tmp_path):
    bad = tmp_path / "alerts.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


def test_load_alerts_missing_top_key(tmp_path):
    bad = tmp_path / "alerts.json"
    bad.write_text(json.dumps({"version": 1}), encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


def test_load_alerts_empty_list(tmp_path):
    bad = tmp_path / "alerts.json"
    bad.write_text(json.dumps({"alerts": []}), encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


def test_load_alerts_duplicate_id(tmp_path):
    alert = load_alerts(DATA_PATH)[0]
    bad = tmp_path / "alerts.json"
    bad.write_text(json.dumps({"alerts": [alert, alert]}), encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


def test_load_alerts_invalid_enum(tmp_path):
    alert = dict(load_alerts(DATA_PATH)[0])
    alert["original_severity"] = "CRITICAL"  # 非法枚举
    bad = tmp_path / "alerts.json"
    bad.write_text(json.dumps({"alerts": [alert]}), encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


def test_load_alerts_missing_field(tmp_path):
    alert = dict(load_alerts(DATA_PATH)[0])
    alert.pop("raw_log")
    bad = tmp_path / "alerts.json"
    bad.write_text(json.dumps({"alerts": [alert]}), encoding="utf-8")
    with pytest.raises(AlertDataError):
        load_alerts(bad)


# ── T015: 状态机 transition ──

LEGAL = [
    (PENDING, "start_triage", ANALYZING),
    (ANALYZING, "triage_success", REVIEW),
    (ANALYZING, "triage_failed", FAILED),
    (REVIEW, "confirm", CONFIRMED),
    (REVIEW, "start_triage", ANALYZING),  # 重新研判
    (CONFIRMED, "confirm", CONFIRMED),  # 幂等（FR-007）
    (CONFIRMED, "start_triage", ANALYZING),  # 已确认后重研（R1：新结果回 review 重新确认）
    (FAILED, "start_triage", ANALYZING),  # 重试（FR-008）
]

ILLEGAL = [
    (PENDING, "confirm", CONFIRMED),
    (PENDING, "triage_success", REVIEW),
    (CONFIRMED, "triage_success", REVIEW),
    (FAILED, "confirm", CONFIRMED),
    (ANALYZING, "confirm", CONFIRMED),
    (REVIEW, "triage_success", REVIEW),
]


@pytest.mark.parametrize("current,action,expected", LEGAL)
def test_transition_legal(current, action, expected):
    assert transition(current, action) == expected


@pytest.mark.parametrize("current,action,unused", ILLEGAL)
def test_transition_illegal(current, action, unused):
    with pytest.raises(ValueError):
        transition(current, action)


def test_new_state_map():
    ids = ["ALT-001", "ALT-002"]
    assert new_state_map(ids) == {"ALT-001": PENDING, "ALT-002": PENDING}
