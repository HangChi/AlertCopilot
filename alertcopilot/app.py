"""AlertCopilot 主应用：告警选择 → 详情 → AI 研判 → 人工确认（US1-US5）。

技术栈：Streamlit + 本地 JSON 模拟数据 + session_state（plan.md）。
数据契约：specs/001-soc-alert-triage/contracts/（alerts-data.md / ai-provider.md）。
"""

from __future__ import annotations

import json

import streamlit as st

from alertcopilot.services.ai_provider import AIError, AIValidationError, create_provider
from alertcopilot.services.ai_service import run_triage
from alertcopilot.services.alert_service import (
    ANALYZING,
    CONFIRMED,
    FAILED,
    PENDING,
    REVIEW,
    STATUS_LABELS,
    AlertDataError,
    load_alerts,
    new_state_map,
    transition,
)

DATA_PATH = "alertcopilot/data/alerts.json"

# 中国股市配色不适用；此处按 SOC 常规语义配色（红=风险，绿=良性）
DISPOSITION_LABELS = {
    "suspicious": "可疑",
    "benign_likely": "倾向良性",
    "insufficient_evidence": "证据不足",
}
RISK_COLORS = {"HIGH": "#d32f2f", "MEDIUM": "#f57c00", "LOW": "#2e7d32", "UNKNOWN": "#757575"}

# 详情区字段顺序与展示名（US1 场景 2）
DETAIL_FIELDS = (
    ("alert_id", "告警 ID"),
    ("alert_name", "告警名称"),
    ("event_time", "事件时间"),
    ("source_ip", "来源 IP"),
    ("target_ip", "目标 IP"),
    ("asset_name", "资产名"),
    ("rule_name", "触发规则"),
    ("original_severity", "原始风险等级"),
    ("scenario", "场景"),
)


def init_session_state() -> None:
    """初始化会话状态（T011）。数据加载失败时抛 AlertDataError 由页面统一提示（FR-012）。"""
    if "alerts" not in st.session_state:
        st.session_state.alerts = load_alerts(DATA_PATH)
    if "states" not in st.session_state:
        st.session_state.states = new_state_map([a["alert_id"] for a in st.session_state.alerts])
    if "triage_results" not in st.session_state:
        st.session_state.triage_results = {}
    if "current_alert_id" not in st.session_state:
        st.session_state.current_alert_id = None
    if "ai_error" not in st.session_state:
        st.session_state.ai_error = None
    if "provider_mode" not in st.session_state:
        st.session_state.provider_mode = create_provider().mode


def current_alert() -> dict | None:
    for alert in st.session_state.alerts:
        if alert["alert_id"] == st.session_state.current_alert_id:
            return alert
    return None


# ── 渲染函数 ──


def render_header() -> None:
    st.title("🛡️ AlertCopilot — AI 安全告警智能研判")
    col_left, col_right = st.columns([3, 1])
    with col_left:
        st.caption(
            "面向 SOC 分析师的告警初步研判辅助工具：AI 输出结构化可复核结果，人保留最终决策。"
        )
    with col_right:
        mode = st.session_state.provider_mode
        label = "模拟研判" if mode == "mock" else "真实模型研判"
        st.markdown(f"**模式：`{label}`**")
    # 数据来源声明（FR-010）
    st.info("⚠️ 当前展示为 **模拟数据**（scripts/generate_alerts.py 生成），仅用于演示与验证。")


def render_alert_list() -> None:
    st.subheader("📋 告警列表")
    alerts = st.session_state.alerts
    if not alerts:
        st.warning("无告警数据。")
        return
    states = st.session_state.states

    items = []
    for alert in alerts:
        alert_id = alert["alert_id"]
        state = states.get(alert_id, PENDING)
        severity = alert["original_severity"]
        color = RISK_COLORS.get(severity, "#757575")
        state_label = STATUS_LABELS.get(state, state)
        line = (
            f"**{alert['alert_name']}** · `{alert_id}` · "
            f"来源 {alert['source_ip']} · "
            f"风险 <span style='color:{color}'>{severity}</span> · "
            f"状态 **{state_label}**"
        )
        items.append((alert_id, line))

    selected = st.radio(
        "选择一条告警查看详情：",
        options=[item[0] for item in items],
        format_func=lambda i: next(line for aid, line in items if aid == i),
        index=None,
        label_visibility="collapsed",
    )
    if selected is not None:
        st.session_state.current_alert_id = selected


def render_detail() -> None:
    st.subheader("🔍 告警详情")
    alert = current_alert()
    if alert is None:
        st.caption("← 从左侧选择一条告警开始研判。")
        return

    for key, label in DETAIL_FIELDS:
        value = alert.get(key, "")
        st.markdown(f"**{label}**：`{value}`")

    raw_log = alert.get("raw_log", "")
    st.markdown("**原始日志**：")
    if len(raw_log) > 300:  # 过长截断展示，不静默丢弃（Edge Case / PRD 5.6）
        st.code(raw_log[:300] + "\n……（日志过长已截断）", language=None)
    else:
        st.code(raw_log or "（无原始日志）", language=None)

    context = alert.get("context")
    st.markdown("**上下文**：")
    if context:
        st.json(context)
    else:
        st.caption("（无上下文）")


def render_triage_area() -> None:
    st.subheader("🤖 AI 研判")
    alert = current_alert()
    if alert is None:
        st.caption("未选中告警，无法研判。")
        return

    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 错误提示区（US4 / FR-008）——渲染在最上方，失败时不展示任何结果
    if st.session_state.ai_error is not None:
        error = st.session_state.ai_error
        if error.get("kind") == "config":
            st.error("未配置 AI 服务，请设置环境变量或切换到模拟研判模式。")
        elif error.get("kind") == "network":
            st.error("AI 服务连接失败或超时，请重试。")
        else:
            st.error("AI 返回内容无法解析或不符合格式，请重试。")

    # 已有结果（仅 review 状态展示，校验通过才渲染，FR-006）
    result = st.session_state.triage_results.get(alert_id)
    if result is not None:
        st.markdown("#### 研判结果（仅供复核参考，最终决策由分析师作出）")
        if st.session_state.provider_mode == "mock":
            st.caption("（模拟研判 — 由 MockProvider 生成，不代表真实模型输出）")

        disposition = result["disposition"]
        risk = result["risk_level"]
        color = RISK_COLORS.get(risk, "#757575")
        cols = st.columns(4)
        cols[0].markdown(f"**行为定性**：{DISPOSITION_LABELS.get(disposition, disposition)}")
        cols[1].markdown(f"**风险等级**：<span style='color:{color}'>{risk}</span>", unsafe_allow_html=True)
        cols[2].markdown(f"**攻击类型**：{result['attack_type']}")
        cols[3].markdown(f"**结论**：{result['summary']}")

        with st.expander("📌 证据（直接可见）", expanded=True):
            for item in result["evidence"]:
                st.markdown(f"- {item}")
            if not result["evidence"]:
                st.caption("（无直接证据）")

        with st.expander("❓ 信息缺口 / 推断", expanded=True):
            for item in result["uncertainties"]:
                st.markdown(f"- {item}")
            if not result["uncertainties"]:
                st.caption("（无明显信息缺口）")

        with st.expander("💡 处置建议", expanded=True):
            for item in result["recommendations"]:
                st.markdown(f"- {item}")
            if not result["recommendations"]:
                st.caption("（无建议）")

    # 按钮区：研判 / 重试 / 确认
    analyzing = state == ANALYZING
    btn_col1, btn_col2 = st.columns([1, 1])

    with btn_col1:
        if analyzing:
            st.button("⏳ 研判中…", disabled=True)
        else:
            label = "重试研判" if state == FAILED else "开始 AI 研判"
            if st.button(label, key=f"triage_{alert_id}", use_container_width=True):
                # spinner 提供加载态（FR-004）；完成后 rerun 让结果用新状态渲染
                with st.spinner("AI 研判中，请稍候…"):
                    do_triage(alert)
                st.rerun()

    with btn_col2:
        if state == REVIEW:
            if st.button("✅ 确认研判", key=f"confirm_{alert_id}", use_container_width=True):
                confirm_triage(alert_id)
                st.rerun()
        elif state == CONFIRMED:
            st.success("已确认 — 该告警处置完成。")
        else:
            st.button("确认研判（需先完成研判）", disabled=True, use_container_width=True)


def do_triage(alert: dict) -> None:
    """触发研判：pending/FAILED/REVIEW → analyzing → 调用 → review / failed（FR-004/008）。
    按钮回调内同步执行，由 st.spinner 提供加载态；结果在同一轮 rerun 内渲染。"""
    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 研判中防重复触发（FR-004）
    if state == ANALYZING:
        st.warning("研判进行中，请稍候。")
        return

    try:
        st.session_state.states[alert_id] = transition(state, "start_triage")
        provider = create_provider()
        result = run_triage(alert, provider)
        st.session_state.triage_results[alert_id] = result
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_success")
        st.session_state.ai_error = None
    except (AIError, AIValidationError) as exc:
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_failed")
        st.session_state.ai_error = {"kind": exc.kind, "message": str(exc)}
    except AlertDataError as exc:
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_failed")
        st.session_state.ai_error = {"kind": "config", "message": str(exc)}


def confirm_triage(alert_id: str) -> None:
    """人工确认：仅 review 可用，已确认幂等（FR-007）。"""
    state = st.session_state.states[alert_id]
    if state not in (REVIEW, CONFIRMED):
        st.warning("仅当研判完成且处于待确认状态时可确认。")
        return
    st.session_state.states[alert_id] = transition(state, "confirm")
    st.session_state.ai_error = None


def main() -> None:
    st.set_page_config(page_title="AlertCopilot — AI 告警研判", page_icon="🛡️", layout="wide")
    try:
        init_session_state()
    except AlertDataError as exc:
        st.error("⚠️ 数据文件缺失或损坏，无法启动：{}".format(exc))
        st.caption("请运行 `python3 scripts/generate_alerts.py` 重新生成数据后刷新页面。")
        st.stop()

    render_header()

    left, right = st.columns([1, 1.4])
    with left:
        render_alert_list()
        render_detail()
    with right:
        render_triage_area()


if __name__ == "__main__":
    main()
