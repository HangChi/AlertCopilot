"""attack_map 单测（T301~T304）：目录查询 / 场景推荐 / 宽松规范化 / 目录完整性。

契约：specs/003-attack-mapping/contracts/attack-map-normalize.md §1 / §2
"""

from __future__ import annotations

import re

import pytest

from alertcopilot.services.attack_map import (
    ATTACK_TECHNIQUES,
    SCENARIO_TECHNIQUES,
    by_id,
    normalize_technique_id,
    normalize_techniques,
    suggest_for,
)

ID_PATTERN = re.compile(r"^T\d{4}(\.\d{3})?$")


def _mapping(technique_id: str = "T1110", **overrides) -> dict:
    base = {
        "technique_id": technique_id,
        "tactic": "Credential Access",
        "name": "Brute Force",
        "confidence": "high",
        "description": "模型自带说明",
    }
    base.update(overrides)
    return base


# ── T301: by_id（契约 §1.1 用例表逐条）──


def test_by_id_exact_hit():
    technique = by_id("T1110.001")
    assert technique is not None
    assert technique["technique_id"] == "T1110.001"
    assert technique["tactic"] == "Credential Access"
    assert technique["name"] == "Password Guessing"


def test_by_id_case_drift():
    """t1110（小写）→ 规范化后命中 T1110。"""
    technique = by_id("t1110")
    assert technique is not None
    assert technique["technique_id"] == "T1110"


def test_by_id_format_drift_sub_technique_padding():
    """T1110.1（子编号位数不足）→ 补零为 T1110.001 后命中。"""
    technique = by_id("T1110.1")
    assert technique is not None
    assert technique["technique_id"] == "T1110.001"


def test_by_id_unknown_returns_none():
    assert by_id("T9999") is None


@pytest.mark.parametrize("bad", ["", "   ", None, 123, [], {}, "not-an-id", "T1110.0001"])
def test_by_id_invalid_input_returns_none(bad):
    """空 / 非字符串 / 无法规范化 → None，不抛异常（R-308）。"""
    assert by_id(bad) is None


def test_by_id_returns_copy():
    """返回副本：修改返回值不污染静态目录（A-2）。"""
    technique = by_id("T1110")
    assert technique is not None
    technique["name"] = "HACKED"
    assert ATTACK_TECHNIQUES["T1110"]["name"] == "Brute Force"


# ── T301: normalize_technique_id 辅助 ──


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("T1110", "T1110"),
        ("t1110", "T1110"),
        ("T 1110", "T1110"),
        (" T1110.1 ", "T1110.001"),
        ("t1078.4", "T1078.004"),
        ("T1046", "T1046"),
    ],
)
def test_normalize_technique_id(raw, expected):
    assert normalize_technique_id(raw) == expected


@pytest.mark.parametrize("bad", ["", None, "1110", "T", "TABCD", "X1110", 42])
def test_normalize_technique_id_invalid(bad):
    assert normalize_technique_id(bad) is None


# ── T302: suggest_for（契约 §1.2 用例表逐条）──


def test_suggest_for_ssh_bruteforce():
    ids = [t["technique_id"] for t in suggest_for("ssh_bruteforce")]
    assert ids == ["T1110", "T1110.001"]


def test_suggest_for_anomalous_login():
    ids = [t["technique_id"] for t in suggest_for("anomalous_login")]
    assert ids == ["T1078", "T1078.001"]


def test_suggest_for_port_scan():
    ids = [t["technique_id"] for t in suggest_for("port_scan")]
    assert ids == ["T1046"]


def test_suggest_for_normal_login_empty():
    """良性场景不推荐攻击技术（spec Edge Case 决策）。"""
    assert suggest_for("normal_login") == []


def test_suggest_for_duplicate_empty():
    assert suggest_for("duplicate") == []


@pytest.mark.parametrize("bad", ["", "unknown_scenario", None, 1])
def test_suggest_for_unknown_empty(bad):
    assert suggest_for(bad) == []


def test_suggest_for_returns_full_technique_objects():
    technique = suggest_for("port_scan")[0]
    assert set(technique.keys()) == {"technique_id", "tactic", "name", "description", "url"}


# ── T303: normalize_techniques（契约 §2.1 输入-输出行为表全量）──


def test_normalize_missing_or_none_returns_empty():
    assert normalize_techniques(None) == []
    assert normalize_techniques(ATTACK_TECHNIQUES.get("__missing__")) == []  # None


def test_normalize_empty_list_returns_empty():
    """空数组合法（良性场景），返回 []。"""
    assert normalize_techniques([]) == []


@pytest.mark.parametrize("bad", [{"a": 1}, "T1110", 42, 3.5, True])
def test_normalize_non_list_returns_empty(bad):
    """非数组 → 整字段按未映射处理（R-301）。"""
    assert normalize_techniques(bad) == []


def test_normalize_drops_non_dict_elements():
    raw = ["T1110", None, 42, _mapping("T1046")]
    result = normalize_techniques(raw)
    assert [m["technique_id"] for m in result] == ["T1046"]


def test_normalize_drops_missing_required_fields():
    raws = [
        _mapping(),  # 基线合法
        {"tactic": "Credential Access", "name": "Brute Force", "confidence": "high"},  # 缺 ID
        {"technique_id": "T1110", "name": "Brute Force", "confidence": "high"},  # 缺 tactic
        {"technique_id": "T1110", "tactic": "Credential Access", "confidence": "high"},  # 缺 name
        _mapping("T1046", tactic="   "),  # tactic 空白
        _mapping("T1046", name=""),  # name 空串
    ]
    result = normalize_techniques(raws)
    assert [m["technique_id"] for m in result] == ["T1110"]


def test_normalize_keeps_id_drift_with_canonical_id():
    """ID 漂移 → 规范化后保留，输出使用目录规范 ID。"""
    result = normalize_techniques([_mapping("t1110.1")])
    assert len(result) == 1
    assert result[0]["technique_id"] == "T1110.001"


def test_normalize_filters_unknown_id_keeps_rest():
    """未知 ID 过滤该条，其余保留（部分映射，R-305）。"""
    raw = [_mapping("T9999"), _mapping("T1110"), _mapping("T1046")]
    result = normalize_techniques(raw)
    assert [m["technique_id"] for m in result] == ["T1110", "T1046"]


@pytest.mark.parametrize("bad_confidence", ["very_high", "HIGHEST", 1, 0.5, ["high"]])
def test_normalize_drops_invalid_confidence(bad_confidence):
    raw = [_mapping("T1110", confidence=bad_confidence), _mapping("T1046")]
    result = normalize_techniques(raw)
    assert [m["technique_id"] for m in result] == ["T1046"]


def test_normalize_defaults_missing_confidence_to_medium():
    raw = [{"technique_id": "T1110", "tactic": "Credential Access", "name": "Brute Force"}]
    result = normalize_techniques(raw)
    assert result[0]["confidence"] == "medium"


def test_normalize_fills_description_from_catalog():
    """description 缺失 → 从目录补（与界面展开说明一致，FR-306）。"""
    raw = [{"technique_id": "T1046", "tactic": "Discovery", "name": "Network Service Discovery", "confidence": "low"}]
    result = normalize_techniques(raw)
    assert result[0]["description"] == ATTACK_TECHNIQUES["T1046"]["description"]


def test_normalize_keeps_model_description():
    result = normalize_techniques([_mapping("T1110")])
    assert result[0]["description"] == "模型自带说明"


def test_normalize_all_invalid_returns_empty():
    """全部元素非法 → []（界面显示未映射占位）。"""
    raw = [_mapping("T9999"), {"technique_id": "T1110"}, "junk", None]
    assert normalize_techniques(raw) == []


def test_normalize_output_field_set_fixed():
    result = normalize_techniques([_mapping("T1110"), _mapping("T1046", tactic="Discovery", name="Network Service Discovery")])
    for mapping in result:
        assert set(mapping.keys()) == {"technique_id", "tactic", "name", "confidence", "description"}


def test_normalize_preserves_order_and_determinism():
    """保序（M-1）+ 确定性：相同输入必得相同输出（R-303 固定映射先例）。"""
    raw = [_mapping("T1110"), _mapping("T1046", tactic="Discovery", name="Network Service Discovery"), _mapping("T1078.004", tactic="Initial Access", name="Cloud Accounts")]
    first = normalize_techniques(raw)
    second = normalize_techniques(raw)
    assert [m["technique_id"] for m in first] == ["T1110", "T1046", "T1078.004"]
    assert first == second


def test_normalize_does_not_mutate_input():
    raw = [_mapping("t1110.1")]
    snapshot = [dict(raw[0])]
    normalize_techniques(raw)
    assert raw == snapshot


# ── T304: 目录完整性（A-1 / A-2 / SC-303）──


def test_catalog_ids_canonical_and_unique():
    ids = list(ATTACK_TECHNIQUES.keys())
    assert len(ids) == len(set(ids))
    for technique_id in ids:
        assert ID_PATTERN.match(technique_id), technique_id


def test_catalog_entries_complete():
    for technique_id, technique in ATTACK_TECHNIQUES.items():
        assert technique["technique_id"] == technique_id
        for field in ("tactic", "name", "description", "url"):
            assert isinstance(technique[field], str) and technique[field].strip(), (
                technique_id,
                field,
            )
        assert technique["url"].startswith("https://attack.mitre.org/techniques/")


def test_catalog_covers_all_fixed_scenarios():
    """SC-301：固定样本 5 类场景的映射锚点均在目录内（normal_login/duplicate 为空）。"""
    assert set(SCENARIO_TECHNIQUES.keys()) == {
        "ssh_bruteforce",
        "anomalous_login",
        "port_scan",
        "normal_login",
        "duplicate",
    }
    for scenario, ids in SCENARIO_TECHNIQUES.items():
        for technique_id in ids:
            assert technique_id in ATTACK_TECHNIQUES, (scenario, technique_id)


def test_catalog_size_is_curated_not_full():
    """精简目录：6~12 条（spec Assumptions：非完整 ATT&CK 全量库）。"""
    assert 6 <= len(ATTACK_TECHNIQUES) <= 12


def test_confidence_labels_single_source():
    """置信度展示名单一来源：导出与界面共用 attack_map，避免两处各写一份后漂移（O3）。"""
    from alertcopilot.services import attack_map, exports

    assert exports.CONFIDENCE_LABELS is attack_map.CONFIDENCE_LABELS
