"""ai_provider / ai_service 单测：校验器（T012）+ RealProvider 配置/解析（T017）+ Mock 差异化。"""

from __future__ import annotations

import json
import os

import pytest

from alertcopilot.services.ai_provider import (
    AIError,
    AIValidationError,
    MockProvider,
    RealProvider,
    create_provider,
    validate_triage_result,
)
from alertcopilot.services.ai_service import build_user_message, run_triage
from alertcopilot.services.alert_service import load_alerts

DATA_PATH = "alertcopilot/data/alerts.json"


def _valid_result(alert_id: str = "ALT-001") -> dict:
    return {
        "alert_id": alert_id,
        "disposition": "suspicious",
        "risk_level": "HIGH",
        "attack_type": "SSH 暴力破解",
        "summary": "短时间多次认证失败",
        "evidence": ["12 次认证失败"],
        "uncertainties": [],
        "recommendations": ["核查成功登录记录"],
    }


# ── T012: validate_triage_result ──


def test_validate_ok():
    result = validate_triage_result(_valid_result(), "ALT-001")
    assert result["alert_id"] == "ALT-001"


def test_validate_missing_field():
    bad = _valid_result()
    bad.pop("summary")
    with pytest.raises(AIValidationError):
        validate_triage_result(bad, "ALT-001")


def test_validate_bad_disposition():
    bad = _valid_result()
    bad["disposition"] = "evil"
    with pytest.raises(AIValidationError):
        validate_triage_result(bad, "ALT-001")


def test_validate_bad_risk_level():
    bad = _valid_result()
    bad["risk_level"] = "SEVERE"
    with pytest.raises(AIValidationError):
        validate_triage_result(bad, "ALT-001")


def test_validate_id_mismatch():
    with pytest.raises(AIValidationError):
        validate_triage_result(_valid_result(), "ALT-999")


def test_validate_bad_list_item():
    bad = _valid_result()
    bad["evidence"] = ["ok", ""]
    with pytest.raises(AIValidationError):
        validate_triage_result(bad, "ALT-001")


# ── T012: MockProvider 差异化（contracts §4 全场景）──


def test_mock_all_scenarios_match_contract():
    provider = MockProvider()
    alerts = load_alerts(DATA_PATH)
    seen = {}
    for alert in alerts:
        result = provider.triage(alert)
        # 校验通过
        validate_triage_result(result, alert["alert_id"])
        key = (alert["scenario"], result["disposition"])
        seen[key] = seen.get(key, 0) + 1
    # 每类场景至少一条，且定性符合契约
    assert seen[("ssh_bruteforce", "suspicious")] >= 1
    assert seen[("anomalous_login", "suspicious")] >= 1
    assert seen[("port_scan", "suspicious")] >= 1
    assert seen[("normal_login", "benign_likely")] >= 1
    assert seen[("duplicate", "insufficient_evidence")] >= 1


def test_mock_ssh_high_when_failed_count_ge_10():
    alert = {
        "alert_id": "ALT-X1",
        "scenario": "ssh_bruteforce",
        "raw_log": "ssh auth failed",
        "context": {"failed_count": 12, "time_window_min": 5},
        "target_ip": "10.0.0.1",
        "source_ip": "203.0.113.8",
        "user_name": "root",
    }
    result = MockProvider().triage(alert)
    assert result["disposition"] == "suspicious"
    assert result["risk_level"] == "HIGH"


def test_mock_ssh_low_when_failed_count_lt_10():
    alert = {
        "alert_id": "ALT-X2",
        "scenario": "ssh_bruteforce",
        "raw_log": "ssh auth failed",
        "context": {"failed_count": 4, "time_window_min": 5},
    }
    result = MockProvider().triage(alert)
    assert result["disposition"] == "suspicious"
    assert result["risk_level"] == "MEDIUM"


def test_mock_missing_raw_log():
    alert = {
        "alert_id": "ALT-X3",
        "scenario": "ssh_bruteforce",
        "raw_log": "",
        "context": {},
    }
    result = MockProvider().triage(alert)
    assert result["disposition"] == "insufficient_evidence"
    assert result["risk_level"] == "UNKNOWN"
    assert result["evidence"] == []
    assert len(result["uncertainties"]) > 0


def test_mock_normal_login_benign():
    alert = {
        "alert_id": "ALT-X4",
        "scenario": "normal_login",
        "raw_log": "login ok",
        "context": {"user_name": "zhangsan", "device": "known", "geo": "shanghai"},
    }
    result = MockProvider().triage(alert)
    assert result["disposition"] == "benign_likely"
    assert result["risk_level"] == "LOW"


# ── VS-05 场景 3：非法返回注入（MOCK_INJECT_INVALID）──


def test_mock_inject_invalid_fails_validation():
    """注入非法结果 → run_triage 严格校验拒绝（AIValidationError, kind=parse），不渲染未校验内容。"""
    alert = load_alerts(DATA_PATH)[0]
    provider = MockProvider(inject_invalid=True)
    with pytest.raises(AIValidationError) as excinfo:
        run_triage(alert, provider)
    assert excinfo.value.kind == "parse"


def test_mock_inject_invalid_off_by_default():
    """默认不注入：MockProvider() 生成结果仍可被校验器接受。"""
    alert = load_alerts(DATA_PATH)[0]
    assert not MockProvider().inject_invalid
    result = run_triage(alert, MockProvider())
    assert result["alert_id"] == alert["alert_id"]


def test_create_provider_mock_inject_env(monkeypatch):
    """MOCK_INJECT_INVALID=1 → 工厂返回注入模式 MockProvider。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setenv("MOCK_INJECT_INVALID", "1")
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", lambda: None)
    provider = create_provider()
    assert provider.mode == "mock"
    assert provider.inject_invalid is True


def test_create_provider_mock_inject_env_off(monkeypatch):
    """MOCK_INJECT_INVALID 未设置/为 0 → 不注入。"""
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.delenv("MOCK_INJECT_INVALID", raising=False)
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", lambda: None)
    assert create_provider().inject_invalid is False


# ── T017: RealProvider 配置缺失 / 解析 ──


def test_real_provider_no_key():
    with pytest.raises(AIError) as excinfo:
        RealProvider(api_key="")
    assert excinfo.value.kind == "config"


def test_real_provider_no_base_url():
    with pytest.raises(AIError) as excinfo:
        RealProvider(api_key="sk-test", base_url="")
    assert excinfo.value.kind == "config"


def test_create_provider_default_mock(monkeypatch):
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", lambda: None)
    assert create_provider().mode == "mock"


def test_create_provider_mock(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "mock")
    assert create_provider().mode == "mock"


def test_create_provider_real_no_key(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "real")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", lambda: None)
    with pytest.raises(AIError) as excinfo:
        create_provider()
    assert excinfo.value.kind == "config"


def test_dotenv_fallback_loads_real(monkeypatch, tmp_path):
    """.env 存在且无环境变量时，create_provider 回落到 .env 的 real 配置。"""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_API_KEY=sk-test-from-env\nLLM_BASE_URL=https://example.com/v1\n"
        "LLM_MODEL=test-model\nAI_PROVIDER=real\n",
        encoding="utf-8",
    )

    def fake_load():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ[k.strip()] = v.strip()

    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", fake_load)
    provider = create_provider()
    assert provider.mode == "real"
    assert provider.api_key == "sk-test-from-env"
    assert provider.model == "test-model"


# ── run_triage 编排（ai_service）──


def test_run_triage_mock_ok():
    alert = load_alerts(DATA_PATH)[0]
    result = run_triage(alert, MockProvider())
    assert result["alert_id"] == alert["alert_id"]


def test_run_triage_bad_provider_result():
    """供应商返回非法结果 → 校验失败（视为研判失败，FR-006）。"""

    class BadProvider:
        mode = "mock"

        def triage(self, alert, messages=None):
            return {"alert_id": alert["alert_id"], "disposition": "evil"}

    alert = load_alerts(DATA_PATH)[0]
    with pytest.raises(AIValidationError):
        run_triage(alert, BadProvider())


def test_build_user_message_contains_fields():
    alert = load_alerts(DATA_PATH)[0]
    text = build_user_message(alert)
    payload = json.loads(text)
    assert payload["alert_id"] == alert["alert_id"]
    assert "raw_log" in payload
    assert "context" in payload


# ── timeout 环境变量容错（_parse_timeout_seconds）──


def test_parse_timeout_invalid_falls_back_default():
    """非法（非数字）LLM_TIMEOUT_SECONDS → 回退默认 30，不抛裸 ValueError。"""
    from alertcopilot.services.ai_provider import _parse_timeout_seconds

    assert _parse_timeout_seconds("abc") == 30
    assert _parse_timeout_seconds("") == 30
    assert _parse_timeout_seconds(None) == 30


def test_parse_timeout_non_positive_falls_back_default():
    from alertcopilot.services.ai_provider import _parse_timeout_seconds

    assert _parse_timeout_seconds("0") == 30
    assert _parse_timeout_seconds("-5") == 30


def test_parse_timeout_valid():
    from alertcopilot.services.ai_provider import _parse_timeout_seconds

    assert _parse_timeout_seconds("15") == 15


def test_create_provider_real_bad_timeout_env(monkeypatch):
    """LLM_TIMEOUT_SECONDS 为垃圾值时 create_provider 不崩溃，回退默认 30s。"""
    monkeypatch.setenv("AI_PROVIDER", "real")
    monkeypatch.setenv("LLM_API_KEY", "sk-test")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "not-a-number")
    monkeypatch.setattr("alertcopilot.services.ai_provider._load_dotenv", lambda: None)
    provider = create_provider()
    assert provider.timeout == 30
