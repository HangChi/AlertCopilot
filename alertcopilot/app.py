"""AlertCopilot 主应用：告警选择 → 详情 → AI 研判 → 人工确认（US1-US5）。

技术栈：Streamlit + 本地 JSON 模拟数据 + session_state（plan.md）。
数据契约：specs/001-soc-alert-triage/contracts/（alerts-data.md / ai-provider.md）。
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timedelta

import streamlit as st

from alertcopilot import ui_theme
from alertcopilot.services.ai_provider import (
    AIError,
    AIProvider,
    AIValidationError,
    MockProvider,
    create_provider,
)
from alertcopilot.services.ai_service import load_system_prompt, run_triage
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
from alertcopilot.services.attack_map import CONFIDENCE_LABELS, by_id
from alertcopilot.services.enrichment import asset_importance_label, threat_intel_label
from alertcopilot.services.exports import (
    DISPOSITION_LABELS,
    build_export_json,
    build_export_markdown,
)
from alertcopilot.services.grouping import (
    VALID_FILTERS,
    apply_filter,
    build_alert_groups,
    compute_summary,
)
from alertcopilot.services.history import record_history_entry, set_history_confirmed
from alertcopilot.services.feedback import (
    FEEDBACK_LABELS,
    FEEDBACK_TYPES,
    apply_prompt_optimization,
    generate_suggestions,
    record_feedback,
    summarize_feedback,
)
from alertcopilot.services.smart_grouping import build_smart_groups, merge_smart_groups

DATA_PATH = "alertcopilot/data/alerts.json"
# 中国股市配色不适用；此处按 SOC 常规语义配色（红=风险，绿=良性）。
# 调色板单一定义在 ui_theme，供 STYLE 注入与内联 <span> 着色共用。
RISK_COLORS = ui_theme.RISK_COLORS

# 行为定性 → 展示色（与风险色分离：定性用「语义色」，风险用「等级色」）
DISPOSITION_TONES = {
    "suspicious": "warn",
    "benign_likely": "ok",
    "insufficient_evidence": "unk",
}

# ATT&CK 映射置信度展示名：单一来源在 attack_map.CONFIDENCE_LABELS（与导出共用）
# 置信度 → 三段刻度（右侧微型刻度，避免只能靠文字判断）
CONFIDENCE_LEVELS = {"high": 3, "medium": 2, "low": 1}

# 未映射占位说明（按场景区分，spec Edge Case / FR-307）
MAPPING_PLACEHOLDERS = {
    "normal_login": "良性行为，不映射攻击技术。",
    "duplicate": "重复告警不单独映射技术——请参考聚合组主告警的映射结果。",
}
MAPPING_PLACEHOLDER_DEFAULT = "未匹配到已知 ATT&CK 技术。"

# 筛选器展示名（与 VALID_FILTERS 一一对应，FR-101）
FILTER_LABELS = {"all": "全部", "HIGH": "HIGH", "MEDIUM": "MEDIUM", "LOW": "LOW"}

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

# 队列滚动区高度（px）：约 11 行可见，超出内部滚动——纵向布局下队列不再撑长整页
QUEUE_PANE_HEIGHT = 360


# 聚合分组为展示层纯派生（数据在会话内不变），跨 rerun 缓存避免重复计算。
# st.cache_data 序列化经实测兼容 AlertGroup（__slots__ 类，pickle/deepcopy 均通过）。
# 注意：数据仅在 init_session_state 时加载一次，缓存键基于告警内容而非可变引用。
@st.cache_data(show_spinner=False)
def _cached_groups(alerts: tuple) -> tuple:
    """聚合分组缓存包装：入参转 tuple 保证可哈希；返回 (entries, groups, invalid)。"""
    entries, groups, invalid = build_alert_groups(list(alerts))
    return entries, groups, invalid


@st.cache_data(show_spinner=False)
def _cached_smart_groups(alerts: tuple) -> tuple:
    """启发式聚合缓存包装（004）：返回 (smart_groups, coverage)，纯函数可缓存。"""
    return build_smart_groups(list(alerts))


def _create_provider_safe() -> AIProvider:
    """创建 provider；真实模式配置缺失时降级为 Mock 并记下原因（R3 / 宪法 IV）。

    `RealProvider.__init__` 在缺 Key 时抛 `AIError(kind="config")`，这是设计好的分类错误；
    但它发生在 `init_session_state`，若无人捕获就会让整页崩成 traceback。此处统一兜底：

    - 成功 → 清空 config_warning（用户补齐配置后可自愈）
    - 失败 → 返回 MockProvider（界面仍标注「模拟研判」，符合宪法 III），
      并把原因写入 `config_warning` 供头部显式提示（不得静默降级，宪法 IV）

    do_triage 也走这里，保证「界面说用什么」与「研判实际用什么」永远一致。
    """
    try:
        provider = create_provider()
    except AIError as exc:
        st.session_state.config_warning = str(exc)
        return MockProvider()
    st.session_state.config_warning = None
    return provider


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
    # Y1：错误按 alert_id 分槽存放——原先全局单槽会把 ALT-001 的失败提示显示在 ALT-002 上
    if "ai_errors" not in st.session_state:
        st.session_state.ai_errors = {}
    if "config_warning" not in st.session_state:
        st.session_state.config_warning = None
    if "provider_mode" not in st.session_state:
        st.session_state.provider_mode = _create_provider_safe().mode
    # 002 会话键（data-model §4）
    if "severity_filter" not in st.session_state:
        st.session_state.severity_filter = "all"
    if "expanded_groups" not in st.session_state:
        st.session_state.expanded_groups = set()
    if "triage_history" not in st.session_state:
        st.session_state.triage_history = []
    # 004 会话键（data-model §4）：智能组展开态（与 002 expanded_groups 并存）
    if "expanded_smart_groups" not in st.session_state:
        st.session_state.expanded_smart_groups = set()
    # 005 会话键（data-model §4）：反馈记录（追加式）+ 会话级优化 Prompt 副本
    if "feedback_records" not in st.session_state:
        st.session_state.feedback_records = []
    if "optimized_prompt" not in st.session_state:
        st.session_state.optimized_prompt = None
    # 界面主题（深/浅），仅会话级
    if "theme" not in st.session_state:
        st.session_state.theme = "dark"


def current_alert() -> dict | None:
    for alert in st.session_state.alerts:
        if alert["alert_id"] == st.session_state.current_alert_id:
            return alert
    return None


def _select_alert(alert_id: str) -> None:
    """切换当前告警，并同步队列 radio 的会话值（Y4：消除「选中态」两套真相）。

    MUST 作为 widget 回调（`on_click`）调用：Streamlit 只允许在回调内或控件实例化前改写
    该控件的会话值；在按钮的 `if` 分支里直接赋值会抛 StreamlitAPIException。

    若目标告警已被当前筛选过滤掉，radio 会把值重置为 None（实测，不报错）——
    此时详情区仍展示该告警，属预期：筛选只影响队列，不强制关掉正在看的告警。
    """
    st.session_state.current_alert_id = alert_id
    st.session_state.alert_selector = alert_id


def _mark_triage_failed(alert_id: str, kind: str, message: str) -> None:
    """置 failed 并记录**本告警**的错误（Y1 / Y3）。

    仅在状态确为 analyzing 时迁移：若异常发生在 start_triage 之前（如状态已 confirmed），
    再次 transition 会二次抛错、把「记录错误」变成新的崩溃点。
    """
    if st.session_state.states.get(alert_id) == ANALYZING:
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_failed")
    st.session_state.ai_errors[alert_id] = {"kind": kind, "message": message}


# ── 渲染函数 ──


def render_header() -> None:
    """顶部品牌条（替代 st.title：一屏之内把「产品/模式/数据声明」压到一行）。"""
    # 头部：左＝品牌/说明/声明，右＝主题切换（右上角）。横线单独整宽绘制，
    # 否则分栏后横线只延伸到左列边界。
    # 品牌 / 状态胶囊 / 主题按钮同处一个横向容器：三者是同一 flex 行的兄弟节点，
    # 天然共行居中。此前用 st.columns 分列时，Streamlit 内层 flex 包装会把列高压到
    # 35px（内容 51px），按钮比胶囊高出一截，怎么调 padding 都对不齐。
    with st.container(horizontal=True, key="headrow", vertical_alignment="center"):
        st.markdown(ui_theme.brand_html(), unsafe_allow_html=True)
        st.markdown(
            ui_theme.pills_html(st.session_state.provider_mode), unsafe_allow_html=True
        )
        _render_theme_toggle()

    st.markdown("<div class='ac-rule'></div>", unsafe_allow_html=True)
    # 数据来源声明（FR-010）：置于横线之下，文字不与线相贴
    st.markdown(
        "<div class='ac-note'>⚠️ 当前展示为模拟数据（scripts/generate_alerts.py 生成），"
        "仅用于演示与验证，不代表真实环境告警分布或准确率。</div>",
        unsafe_allow_html=True,
    )

    # R3：真实模式配置不可用时显式告知降级原因，避免「以为在调真模型，其实在用 Mock」
    warning = st.session_state.get("config_warning")
    if warning:
        st.warning(
            "真实模型配置不可用（{}），已自动降级为**模拟研判**。"
            "补齐环境变量后重新研判即可恢复。".format(warning)
        )


def _render_theme_toggle() -> None:
    """明暗主题切换（会话级）。图标表示「切换后的目标」，hover 有文字说明。"""
    dark = st.session_state.get("theme", "dark") == "dark"
    if st.button(
        "🌙" if dark else "☀️",
        key="theme_toggle",
        help="切换到浅色主题" if dark else "切换到深色主题",
    ):
        st.session_state.theme = "light" if dark else "dark"
        st.rerun()


def render_stats(summary: dict) -> None:
    """顶部统计三数字（FR-102/103）：总数（过滤后条目）/ 高风险 / 待研判。"""
    cols = st.columns(3, gap="small")
    cols[0].metric("告警总数", summary["total"])
    cols[1].metric("高风险", summary["high"])
    cols[2].metric("待研判", summary["pending"])


def render_filter() -> str:
    """风险等级筛选器（FR-101）；返回当前过滤条件。

    label 视觉隐藏但保留 aria-label：视觉上呈现为分段控件（design §4）。

    ⚠️ 只传 key、不传 index：index 随筛选值变化会改变 widget 身份，Streamlit 把每次
    切换都当成「新建控件」并用默认值渲染 → 表现为第一次点击不生效、要再点一次。
    key 交给 Streamlit 托管后，值存于 session_state["severity_filter"]（init 里给默认值）。
    """
    return st.radio(
        "按风险等级筛选：",
        options=list(VALID_FILTERS),
        format_func=lambda v: FILTER_LABELS[v],
        horizontal=True,
        label_visibility="collapsed",
        key="severity_filter",
    )


def _entry_label(entry: dict) -> str:
    """展示条目标识：智能组 / 预埋聚合组 / 普通告警（FR-404 / FR-108）。"""
    if entry.get("group_kind") == "heuristic":
        return "智能聚合 · {} · +{} 相似".format(
            entry["master"]["alert_name"], entry["similar_count"]
        )
    if "master" in entry:
        master = entry["master"]
        return "{} · {} · +{} 重复".format(
            master["alert_name"], master["alert_id"], entry["duplicate_count"]
        )
    return "{} · {}".format(entry["alert_name"], entry["alert_id"])


def _entry_alert_id(entry: dict) -> str:
    """展示条目标识对应的 alert_id（聚合条目取主告警 id，G-3 保证不重叠）。"""
    return entry["master"]["alert_id"] if "master" in entry else entry["alert_id"]


def render_pipeline() -> tuple[list, dict, dict]:
    """渲染管线（顺序即契约）+ 工具栏（筛选 + 统计，FR-101/102/103）。

    先预埋聚合 → 再启发式聚合 → 合并条目 → 过滤 → 统计（004 contracts §0）；
    返回 (filtered, groups, smart_coverage) 供列表/展开区/页脚消费。

    版式：筛选与统计同处一行工具栏（左筛选 / 右统计），不再占满整屏宽度。
    """
    alerts = st.session_state.alerts
    states = st.session_state.states
    entries, groups, invalid = _cached_groups(tuple(alerts))
    smart_groups, coverage = _cached_smart_groups(tuple(alerts))
    entries = merge_smart_groups(entries, list(smart_groups))

    # 工具栏：筛选 / 统计 / 主题切换共用一张卡片。
    # 三者宽度差异大（筛选窄、统计宽），独立成块会留下大段空隙；同一边框内则读作留白。
    with st.container(key="toolbar"):
        col_filter, col_stats = st.columns(
            [1, 1.35], gap="medium", vertical_alignment="center"
        )
        with col_filter:
            severity_filter = render_filter()

        filtered = apply_filter(entries, severity_filter)
        summary = compute_summary(states, filtered)

        with col_stats:
            render_stats(summary)

    # 防御式提示（FR-112）：无效 duplicate_of 引用按普通告警展示并给出提示
    if invalid:
        st.caption(
            "⚠️ 存在无效的 duplicate_of 引用（已按普通告警展示）："
            + ", ".join(sorted(invalid))
        )
    return filtered, groups, coverage


def render_alert_list(filtered: list, groups: dict) -> None:
    st.subheader("📋 告警列表")
    alerts = st.session_state.alerts
    if not alerts:
        st.warning("无告警数据。")
        return
    states = st.session_state.states
    if not filtered:
        st.caption("当前筛选条件下无展示条目。")
        return

    items = []
    status_rows = []
    severities = []
    for entry in filtered:
        alert_id = _entry_alert_id(entry)
        state = states.get(alert_id, PENDING)
        severity = (
            entry["master"]["original_severity"]
            if "master" in entry
            else entry["original_severity"]
        )
        state_label = STATUS_LABELS.get(state, state)
        # radio option：稳定纯文本 label（不依赖动态 states、无富文本）。
        # ⚠️ 2026-12-01 实测：format_func 若返回「含状态文本 + **/span 富文本」的动态 label，
        # 研判/确认后 states 变化会把 widget 识别为新组件 → DOM 选中态丢失、
        # 后续 rerun 把完整富文本 label 污染为 option value（on_change 收到非法值）→ 详情区丢失当前告警。
        # 故 widget 只承载稳定标识「告警名 · ID」，动态状态行独立渲染在 radio 右侧同高的一列。
        items.append((alert_id, _entry_label(entry)))
        severities.append(severity)
        # 紧凑元数据行：IP · 等级 · 状态。等级文字本身即风险语义（红/橙/绿为其强化），
        # 不再重复写「风险」二字——1280 宽度下多这两个字会把「状态」挤出列外。
        # IP/等级/状态虽来自受控 JSON，仍统一 escape：与全仓库 HTML 输出约定一致，
        # 也让「这份数据将来换成外部来源」时不必回头补漏。
        status_rows.append(
            "{} · <span class='sev-tag s-{}'>{}</span> · 状态 **{}**".format(
                html.escape(
                    str(entry["master"]["source_ip"] if "master" in entry else entry["source_ip"])
                ),
                html.escape(str(severity)),
                html.escape(str(severity)),
                html.escape(str(state_label)),
            )
        )

    # 预构建 aid → label 映射：radio format_func 由 O(n) 线性查找降为 O(1) 字典查询
    labels_by_id = {aid: line for aid, line in items}

    # 告警选择器：固定 key + on_change 写入 current_alert_id。
    # 用回调而非渲染后赋值——否则历史回跳/组内「查看」按钮设置的 current_alert_id
    # 会在 rerun 时被 radio 的旧 widget 状态覆盖（修复 2026-12-01 AppTest 冒烟发现）。
    def _on_alert_selected() -> None:
        st.session_state.current_alert_id = st.session_state.alert_selector

    # 队列 = 全宽表格：左「名称 · ID · 聚合标记」+ 右「IP · 等级 · 状态」两列同高对齐。
    # 放进限高滚动容器：20 条只占一屏高度，不再把整页撑长（纵向布局的关键）。
    with st.container(height=QUEUE_PANE_HEIGHT, border=False, key="queue_pane"):
        col_pick, col_meta = st.columns([1, 1.35], gap="small", vertical_alignment="top")
        with col_pick:
            # 风险色条按选项序号注入（不改 label 文本，见上方注释）
            ui_theme.queue_row_css(severities)
            st.radio(
                "选择一条告警查看详情：",
                options=[item[0] for item in items],
                format_func=lambda i: labels_by_id[i],
                index=None,
                key="alert_selector",
                on_change=_on_alert_selected,
                label_visibility="collapsed",
            )
        with col_meta:
            with st.container(key="queue_meta"):
                st.markdown("\n\n".join(status_rows), unsafe_allow_html=True)

    # 聚合展开区（FR-109/110）：每个聚合条目下渲染展开/折叠按钮 + 组内明细
    render_group_expanders(filtered, groups)


def render_group_expanders(filtered: list, groups: dict) -> None:
    """聚合条目展开/折叠：预埋组（002 FR-109/110）+ 智能组（004 FR-404/405）。

    两路共用交互形态（展开/折叠 + 明细「查看」），仅来源标注与会话键不同：
    预埋组用 `expanded_groups`、标注「重复告警」；智能组用 `expanded_smart_groups`、标注「智能聚合（启发式）」。
    「查看」入口仅切换 current_alert_id，MUST NOT 调 transition（组内告警可单独研判）。

    版式：未展开的组收成一行「展开条」（横向排布），展开后的组在其下渲染明细——
    否则 7 个按钮纵向堆叠会占掉 7 行，把队列拖长一倍。
    """
    expanded_entries = []
    collapsed = []
    for entry in filtered:
        if "master" not in entry:
            continue
        is_smart = entry.get("group_kind") == "heuristic"
        bucket = (
            st.session_state.expanded_smart_groups if is_smart else st.session_state.expanded_groups
        )
        if entry["master"]["alert_id"] in bucket:
            expanded_entries.append(entry)
        else:
            collapsed.append(entry)

    if collapsed:
        with st.container(horizontal=True, gap="small"):
            for entry in collapsed:
                if entry.get("group_kind") == "heuristic":
                    _render_smart_expand_button(entry)
                else:
                    _render_prebuilt_expand_button(entry)

    for entry in expanded_entries:
        if entry.get("group_kind") == "heuristic":
            _render_smart_group(entry)
        else:
            _render_prebuilt_group(entry, groups)


def _render_detail_row(
    alert: dict, states: dict, prefix: str, view_label: str, button_key: str
) -> None:
    """组内明细行：单行表格（ID / 名称 / 来源 / 时间 / 等级 / 状态）+ 行尾「查看」。

    用 HTML 单行 + 右侧按钮列，而不是「markdown 段落 + 下方按钮」——
    后者每行占两行高度、按钮散落，展开后像一团未排版的文字。
    """
    dup_state = states.get(alert["alert_id"], PENDING)
    severity = alert["original_severity"]
    text = (
        "<div class='ac-grow'>"
        "{prefix}<span class='nm'>{name}</span>"
        "<span class='id'>{aid}</span>"
        "<span class='ip'>{ip}</span>"
        "<span class='tm'>{tm}</span>"
        "<span class='sev-tag s-{sev}'>{sev}</span>"
        "<span class='st'>{state}</span>"
        "</div>"
    ).format(
        prefix=prefix,
        name=html.escape(alert["alert_name"]),
        aid=html.escape(alert["alert_id"]),
        ip=html.escape(alert["source_ip"]),
        tm=html.escape(str(alert["event_time"])[11:]),
        sev=html.escape(severity),
        state=html.escape(STATUS_LABELS.get(dup_state, dup_state)),
    )
    col_text, col_btn = st.columns([1, 0.09], gap="small", vertical_alignment="center")
    with col_text:
        st.markdown(text, unsafe_allow_html=True)
    with col_btn:
        # 走 on_click 回调：在 if 分支里直接写 widget 会话值会抛 StreamlitAPIException
        st.button(
            view_label,
            key=button_key,
            use_container_width=True,
            on_click=_select_alert,
            args=(alert["alert_id"],),
        )


def _render_group_head(title: str, count: int, collapse_label: str, key: str) -> bool:
    """展开态组标题行：左「重复明细 · ALT-003 · 2 条」，右「折叠」按钮。"""
    col_t, col_b = st.columns([1, 0.22], gap="small", vertical_alignment="center")
    with col_t:
        st.markdown(
            "<div class='ac-ghead'>{}<span>{}</span></div>".format(
                html.escape(title), "{} 条".format(count)
            ),
            unsafe_allow_html=True,
        )
    with col_b:
        if st.button(collapse_label, key=key, use_container_width=True):
            return True
    return False


def _render_prebuilt_expand_button(entry: dict) -> None:
    """预埋组：折叠态只渲染一个「展开」按钮（横向排布在展开条里）。"""
    master_id = entry["master"]["alert_id"]
    if st.button(
        f"🔽 展开 {master_id} 重复明细（{entry['duplicate_count']} 条）",
        key=f"expand_{master_id}",
    ):
        st.session_state.expanded_groups.add(master_id)
        st.rerun()


def _render_prebuilt_group(entry: dict, groups: dict) -> None:
    """预埋聚合组（已展开）：组内明细为重复告警（duplicate_of 指向主告警）。"""
    states = st.session_state.states
    master_id = entry["master"]["alert_id"]
    group = groups[master_id]

    with st.container(key="group_detail_{}".format(master_id)):
        closed = _render_group_head(
            f"重复明细 · {master_id}",
            len(group.duplicates),
            f"🔼 折叠 {master_id} 重复明细",
            key=f"collapse_{master_id}",
        )
        if closed:
            st.session_state.expanded_groups.discard(master_id)
            st.rerun()
        for dup in group.duplicates:
            _render_detail_row(
                dup, states, prefix="", view_label="查看", button_key=f"view_dup_{dup['alert_id']}"
            )


def _render_smart_expand_button(entry: dict) -> None:
    """智能组：折叠态只渲染一个「展开」按钮。"""
    master_id = entry["master"]["alert_id"]
    if st.button(
        f"🔽 展开 {master_id} 相似明细（{entry['similar_count']} 条）",
        key=f"expand_smart_{master_id}",
    ):
        st.session_state.expanded_smart_groups.add(master_id)
        st.rerun()


def _render_smart_group(entry: dict) -> None:
    """智能聚合组（已展开）：明细标注「智能聚合（启发式）」，与预埋组来源区分（R-406）。"""
    states = st.session_state.states
    master_id = entry["master"]["alert_id"]
    similar = entry["similar_alerts"]

    with st.container(key="group_detail_{}".format(master_id)):
        closed = _render_group_head(
            f"相似明细 · {master_id}",
            len(similar),
            f"🔼 折叠 {master_id} 相似明细",
            key=f"collapse_smart_{master_id}",
        )
        if closed:
            st.session_state.expanded_smart_groups.discard(master_id)
            st.rerun()
        st.caption("🧠 智能聚合（启发式）：{}".format(entry.get("similarity_reason", "")))
        for alert in similar:
            _render_detail_row(
                alert,
                states,
                prefix="🧠 ",
                view_label="查看相似告警",
                button_key=f"view_similar_{alert['alert_id']}",
            )


def render_detail() -> None:
    st.subheader("🔍 告警详情")
    alert = current_alert()
    if alert is None:
        st.markdown(
            "<div class='ac-empty'>"
            "<div class='ring'><svg viewBox='0 0 24 24'><path d='M4 6h16'/><path d='M4 12h16'/>"
            "<path d='M4 18h9'/></svg></div>"
            "<div><b>从左侧选择一条告警开始研判</b>"
            "<span>选中后在此查看原始字段与日志，并在下方发起 AI 研判</span></div>"
            "</div>",
            unsafe_allow_html=True,
        )
        return

    # 键值网格：9 个字段压成 3 列，等宽字体让 IP / 时间 / ID 竖向对齐（design §3）
    cells = "".join(
        "<div><div class='k'>{}</div><div class='v'>{}</div></div>".format(
            html.escape(label), html.escape(str(alert.get(key, "")))
        )
        for key, label in DETAIL_FIELDS
    )
    st.markdown("<div class='ac-kv'>{}</div>".format(cells), unsafe_allow_html=True)

    raw_log = alert.get("raw_log", "")
    st.markdown("<div class='ac-sub'>原始日志</div>", unsafe_allow_html=True)
    if len(raw_log) > 300:  # 过长截断展示，不静默丢弃（Edge Case / PRD 5.6）
        st.code(raw_log[:300] + "\n……（日志过长已截断）", language=None)
    else:
        st.code(raw_log or "（无原始日志）", language=None)

    context = alert.get("context")
    st.markdown("<div class='ac-sub'>上下文</div>", unsafe_allow_html=True)
    if context:
        _render_context(context)
    else:
        st.caption("（无上下文）")


def _render_context(context: dict) -> None:
    """上下文键值渲染成紧凑 chip 行，而不是 st.json 树。

    st.json 每个键一行、行距大，3 个字段就占 120px；这些字段都是扁平标量/短列表，
    一行 chip 读起来更快，也把详情区高度压掉一半。嵌套结构回退到 st.json。
    """
    if any(isinstance(v, dict) for v in context.values()):
        st.json(context)
        return

    def fmt(value: object) -> str:
        if isinstance(value, (list, tuple)):
            return "、".join(str(item) for item in value)[:60]
        if isinstance(value, bool):
            return "是" if value else "否"
        return str(value)

    chips = "".join(
        "<span class='ac-ctx'><b>{}</b>{}</span>".format(html.escape(str(key)), html.escape(fmt(value)))
        for key, value in context.items()
    )
    st.markdown("<div class='ac-ctxrow'>{}</div>".format(chips), unsafe_allow_html=True)


def render_attack_mapping(result: dict, alert: dict | None) -> None:
    """ATT&CK 技术映射卡片（003 FR-306/FR-307）。

    有映射：每条渲染「技术 ID 徽章 · 战术 · 名称 · 置信度」+ 展开式技术说明与官方链接。
    无映射：按场景显示占位说明，不渲染空卡片（FR-307）。
    字段读取用 `result.get(...) or []`（兼容 001/002 旧结果，FR-302）。
    """
    # 不转义 &：HTML5 允许裸 &（后面不是命名实体），且测试与导出的文本要原样含 "ATT&CK"
    st.markdown("<div class='ac-sub'>🎯 ATT&CK 技术映射</div>", unsafe_allow_html=True)
    techniques = result.get("attack_techniques") or []
    if not techniques:
        scenario = (alert or {}).get("scenario", "")
        st.caption(MAPPING_PLACEHOLDERS.get(scenario, MAPPING_PLACEHOLDER_DEFAULT))
        return

    # 技术行限宽 820：全宽下每行横跨整屏，名称与置信度相隔近一米，扫读成本高
    with st.container(width=820):
        for technique in techniques:
            technique_id = technique.get("technique_id", "")
            catalog = by_id(technique_id) or {}
            name = technique.get("name") or catalog.get("name", "")
            tactic = technique.get("tactic") or catalog.get("tactic", "")
            confidence = technique.get("confidence", "")
            confidence_label = CONFIDENCE_LABELS.get(confidence, confidence)
            # 行式布局：ID 徽章 / 名称 / 战术 / 置信度右对齐——流水句里三者权重相同，扫不出重点
            dots = "".join(
                "<i class='{}'></i>".format("on" if i < CONFIDENCE_LEVELS.get(confidence, 0) else "")
                for i in range(1, 4)
            )
            st.markdown(
                "<div class='ac-tech'>"
                "<span class='id'>{tid}</span>"
                "<span class='nm'>{name}</span>"
                "<span class='tc'>{tactic}</span>"
                "<span class='cf'><span class='dots'>{dots}</span>置信度 {conf}</span>"
                "</div>".format(
                    tid=html.escape(technique_id),
                    name=html.escape(name),
                    tactic=html.escape(tactic),
                    dots=dots,
                    conf=html.escape(confidence_label),
                ),
                unsafe_allow_html=True,
            )
            # 展开式单步查看说明（R-306 / SC-306：不新增页面，操作路径不增深）
            with st.expander("📖 技术说明 · {}".format(technique_id)):
                # Y5：模型文本降级为纯文本（剥链接/图片 + 转义 HTML），不触发外部资源加载
                st.markdown(
                    ui_theme.safe_inline_markdown(
                        technique.get("description")
                        or catalog.get("description")
                        or "（暂无技术说明）"
                    )
                )
                if catalog.get("url"):
                    st.markdown("官方参考：[{}]({})".format(catalog["url"], catalog["url"]))


def render_enrichment(result: dict) -> None:
    """上下文丰富展示（004 FR-408 / R-405）：展开式查看三类上下文来源，供分析师核对 AI 依据。

    无 enrichment（001/002/003 旧结果）时不渲染区块；threat_intel 为 unknown 时给中性说明。
    """
    enrichment = result.get("enrichment") or {}
    if not enrichment:
        return
    # 与 ATT&CK 技术区块同宽 820，避免相邻两个区块右边缘参差
    with st.container(width=820):
        with st.expander("🧩 上下文丰富（资产 / 历史行为 / 威胁情报）"):
            importance = enrichment.get("asset_importance", "normal")
            note = enrichment.get("asset_importance_note") or ""
            st.markdown(
                "**资产重要性**：{}{}".format(
                    asset_importance_label(importance), "（{}）".format(note) if note else ""
                )
            )
            activity = enrichment.get("historical_activity") or {}
            st.markdown("**历史行为**：{}".format(activity.get("note") or "无历史数据"))
            st.markdown(
                "**威胁情报**：{}".format(threat_intel_label(enrichment.get("threat_intel", "unknown")))
            )
            st.caption("来源：内置资产重要性表 / 告警历史实时统计 / 内置威胁情报表（演示数据）")


def render_export_buttons(alert_id: str, result: dict) -> None:
    """导出入口（FR-104/105）：JSON + Markdown 两个下载按钮，零写盘（浏览器端下载）。

    限宽 560：全宽下两个下载按钮各占 500px，按钮比内容更抢眼。
    """
    st.markdown("<div class='ac-sub'>📤 导出研判结果</div>", unsafe_allow_html=True)
    with st.container(width=560):
        col1, col2 = st.columns(2, gap="small")
        col1.download_button(
            "导出 JSON",
            data=build_export_json(result),
            file_name="{}-triage.json".format(alert_id),
            mime="application/json",
            key="export_json_{}".format(alert_id),
            use_container_width=True,
        )
        col2.download_button(
            "导出 Markdown",
            data=build_export_markdown(result),
            file_name="{}-triage.md".format(alert_id),
            mime="text/markdown",
            key="export_md_{}".format(alert_id),
            use_container_width=True,
        )


# ── 005 反馈闭环（评估层只读沉淀，不触发任何状态迁移）──


def _latest_triage_time(alert_id: str) -> str:
    """取该告警最近一次研判的研判时间（反馈幂等键，R-506）；无历史返回空串。"""
    for entry in reversed(st.session_state.triage_history):
        if entry.get("alert_id") == alert_id:
            return entry.get("triage_time", "") or ""
    return ""


_TRIAGE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _next_triage_time(alert_id: str) -> str:
    """生成本次研判时间，并保证与**同一告警**的历史研判不重复（Y7）。

    反馈幂等键是 `alert_id + triage_time`（005 契约，秒级）。同一秒内重复研判会产生
    相同键，新研判会被判成「已反馈」，分析师无法为它打分。此处冲突时顺延 1 秒：

    - 只影响本会话展示的研判时间（最多领先真实时间数秒），不伪造结论
    - 不改契约键语义，避免牵动 005 的纯函数、导出格式与既有测试
    - 按 alert_id 分别判重：不同告警同秒研判本来就互不影响
    """
    used = {
        entry.get("triage_time")
        for entry in st.session_state.triage_history
        if isinstance(entry, dict) and entry.get("alert_id") == alert_id
    }
    stamp = datetime.now().replace(microsecond=0)
    while stamp.strftime(_TRIAGE_TIME_FORMAT) in used:
        stamp += timedelta(seconds=1)
    return stamp.strftime(_TRIAGE_TIME_FORMAT)


def _feedback_for(alert_id: str, triage_time: str) -> dict | None:
    """查找该研判实例已有的反馈（同 alert_id + 同 triage_time）。"""
    for record in reversed(st.session_state.feedback_records):
        if not isinstance(record, dict):
            continue
        if record.get("alert_id") == alert_id and record.get("triage_time") == triage_time:
            return record
    return None


def _triaged_count() -> int:
    """已完成研判数（review/confirmed 且有结果）——反馈率分母，与入口判定同源。"""
    states = st.session_state.states
    results = st.session_state.triage_results
    return sum(
        1 for alert_id, state in states.items() if state in (REVIEW, CONFIRMED) and alert_id in results
    )


def render_feedback_entry(alert: dict, result: dict, triage_time: str) -> None:
    """结果区反馈入口（FR-501 / R-505）：三个类型按钮 + 可选理由（≤200 字）。

    已反馈的研判显示「已反馈」提示并禁用按钮（幂等可见化，US1-S4）。
    """
    alert_id = alert["alert_id"]
    st.markdown("<div class='ac-sub'>🗳️ 研判质量反馈</div>", unsafe_allow_html=True)
    existing = _feedback_for(alert_id, triage_time)
    if existing is not None:
        st.caption(
            "已反馈：{}（{}）—— 同一研判重复提交不会重复记录。".format(
                FEEDBACK_LABELS.get(existing.get("feedback_type"), "未知类型"),
                existing.get("feedback_time", ""),
            )
        )
        return

    # 限宽 560：理由框与三个按钮在全宽下会被拉成 1000px，读起来像表单而非轻量反馈
    with st.container(width=560):
        reason = st.text_input(
            "反馈理由（可选，≤200 字）",
            # key 带 triage_time（Y6）：同一告警重新研判后是新一次反馈，理由框不应预填上次文本
            key="fb_reason_{}_{}".format(alert_id, triage_time),
            max_chars=200,
            placeholder="例如：处置优先级过高，实际为误报",
        )
        labels = {"useful": "👍 有用", "useless": "👎 无用", "misjudged": "⚠️ 误判"}
        cols = st.columns(len(FEEDBACK_TYPES), gap="small")
        for index, feedback_type in enumerate(FEEDBACK_TYPES):
            with cols[index]:
                if st.button(
                    labels[feedback_type],
                    key="fb_{}_{}".format(feedback_type, alert_id),
                    use_container_width=True,
                ):
                    st.session_state.feedback_records = record_feedback(
                        st.session_state.feedback_records,
                        alert,
                        result,
                        triage_time,
                        feedback_type,
                        reason,
                    )
                    st.rerun()


def render_feedback_panel() -> None:
    """反馈统计 / 反馈记录 / 优化建议面板（FR-504/505/506/507）。

    统计与建议实时从 `feedback_records` 派生（纯函数）；无反馈时全部显示空状态、不报错。
    """
    st.subheader("📊 反馈与 Prompt 优化")
    records = st.session_state.feedback_records
    triaged_count = _triaged_count()
    summary = summarize_feedback(records, triaged_count)

    # 纵向布局下反馈面板为全宽，四个指标可一行排开
    cols = st.columns(4, gap="small")
    cols[0].metric("有用", summary["useful"])
    cols[1].metric("无用", summary["useless"])
    cols[2].metric("误判", summary["misjudged"])
    cols[3].metric("反馈率", "{:.0%}".format(summary["feedback_rate"]))
    st.caption("反馈率 = 反馈总数 / 已完成研判数（当前 {} 条研判）".format(triaged_count))

    with st.expander("📋 反馈记录（{} 条）".format(summary["total"])):
        if not records:
            st.caption("暂无反馈记录")
        else:
            for record in records:
                if not isinstance(record, dict):
                    st.caption("（存在一条格式异常的反馈记录，已跳过显示）")
                    continue
                label = FEEDBACK_LABELS.get(record.get("feedback_type"), "未知类型")
                st.markdown(
                    "`{}` · **{}** · {} · {} · {}".format(
                        record.get("alert_id", ""),
                        label,
                        record.get("disposition", ""),
                        record.get("risk_level", ""),
                        record.get("feedback_time", ""),
                    )
                )
                summary_text = (record.get("summary") or "").strip()
                if summary_text:
                    st.caption("AI 建议摘要：{}".format(summary_text[:80]))
                if record.get("reason"):
                    st.caption("理由：{}".format(record.get("reason")))

    st.markdown("**💡 Prompt 优化建议**")
    suggestions = generate_suggestions(summary, records)
    if not suggestions:
        st.caption("暂无反馈，尚无优化建议")
        return

    for suggestion in suggestions:
        st.markdown(
            "**{}** · {}".format(
                suggestion.get("suggestion_id", ""), suggestion.get("trigger", "")
            )
        )
        st.markdown(suggestion.get("suggestion", ""))
        based_on = suggestion.get("based_on") or []
        if based_on:
            st.caption("依据：{}".format("、".join(str(item) for item in based_on[:5])))
        if st.button("应用", key="apply_{}".format(suggestion.get("suggestion_id", ""))):
            # 会话级副本：磁盘模板不变（F-8 / 宪法 III）
            st.session_state.optimized_prompt = apply_prompt_optimization(
                load_system_prompt(), suggestions
            )
            st.rerun()

    if st.session_state.optimized_prompt:
        st.success("会话级 Prompt 优化已应用（模拟，不影响磁盘模板）")
        if st.button("恢复默认 Prompt", key="reset_optimized_prompt"):
            st.session_state.optimized_prompt = None
            st.rerun()


def render_history_panel() -> None:
    """研判历史面板（FR-106/107）：只读快照列表，点击切换 current_alert_id，零状态迁移。"""
    st.subheader("🕓 研判历史")
    history = st.session_state.triage_history
    if not history:
        st.caption("本会话尚未完成研判——完成研判后记录将出现在这里。")
        return
    for idx, entry in enumerate(history):
        # 精简 label：emoji 前缀替代「已确认/待确认」长文本，保留核心字段
        confirmed = "✅" if entry.get("confirmed") else "⏳"
        disposition = DISPOSITION_LABELS.get(entry.get("disposition"), entry.get("disposition"))
        label = "{} {} · {} · {} · {} · {}".format(
            confirmed,
            entry["alert_id"],
            disposition,
            entry.get("risk_level"),
            entry.get("triage_time", ""),
            entry["alert_name"],
        )
        # key 带序号保证唯一（H-1 重复研判会追加同 alert_id 多条记录，纯 alert_id 会冲突）
        # FR-107：仅切换当前告警，MUST NOT 调 transition；on_click 同步队列选中态（Y4）
        st.button(
            label,
            key="history_{}_{}".format(idx, entry["alert_id"]),
            on_click=_select_alert,
            args=(entry["alert_id"],),
        )


def _render_blocks(blocks: list[tuple[str, list, str, str]]) -> None:
    """结果区三段区块（证据 / 信息缺口 / 处置建议），合成一张自适应网格。

    参数为 (标题, 条目, 空状态文案, 图标) 的列表。

    用一次 markdown 输出 CSS grid 而非 st.columns：三张卡在宽屏并列、窄屏自动堆叠，
    不需要按视口分支；每块高度随内容，不会被拉成等高的空壳。
    """
    cards = []
    for title, items, empty_text, icon in blocks:
        if items:
            body = "".join("<li>{}</li>".format(html.escape(str(item))) for item in items)
        else:
            body = "<li style='color:var(--text-3)'>{}</li>".format(html.escape(empty_text))
        cards.append(
            "<div class='ac-block'><div class='h'>{} {}<span class='n'>{}</span></div>"
            "<ul>{}</ul></div>".format(icon, html.escape(title), len(items), body)
        )
    st.markdown("<div class='ac-blocks'>{}</div>".format("".join(cards)), unsafe_allow_html=True)


def _render_triage_actions(alert: dict, state: str) -> None:
    """操作条：研判 / 重试 / 确认（常驻，位于结果之上）。

    放在结果上方而非页尾：研判完要滚动很久才够到「确认」是原界面的主要卡点。
    """
    analyzing = state == ANALYZING
    has_result = st.session_state.triage_results.get(alert["alert_id"]) is not None

    # 动作条限宽：全宽下两个按钮各占 600px 会显得笨重，且离内容过远
    with st.container(width=560):
        btn_col1, btn_col2 = st.columns([1, 1], gap="small")

        with btn_col1:
            if analyzing:
                st.button("⏳ 研判中…", disabled=True)
            else:
                if state == FAILED:
                    label = "重试研判"
                elif has_result:
                    # 已有结果时按钮文案必须是「重新研判」——否则「开始研判」会被误读为未研判过
                    label = "重新研判"
                else:
                    label = "开始 AI 研判"
                # 已有结果后，「确认」才是唯一主操作；「重新研判」降为次级，避免两个同权重主按钮
                if st.button(
                    label,
                    key=f"triage_{alert['alert_id']}",
                    use_container_width=True,
                    type="secondary" if has_result else "primary",
                ):
                    # spinner 提供加载态（FR-004）；完成后 rerun 让结果用新状态渲染
                    with st.spinner("AI 研判中，请稍候…"):
                        do_triage(alert)
                    st.rerun()

        with btn_col2:
            if state == REVIEW:
                if st.button(
                    "✅ 确认研判",
                    key=f"confirm_{alert['alert_id']}",
                    use_container_width=True,
                    type="primary",
                ):
                    confirm_triage(alert["alert_id"])
                    st.rerun()
            elif state == CONFIRMED:
                st.success("已确认 — 该告警处置完成。")
            else:
                st.button("确认研判（需先完成研判）", disabled=True, use_container_width=True)


def render_triage_area() -> None:
    st.subheader("🤖 AI 研判")
    alert = current_alert()
    if alert is None:
        st.caption("未选中告警，无法研判。")
        return

    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 错误提示区（US4 / FR-008）——按当前告警取错误，切换告警不会看到别人的失败原因（Y1）
    error = st.session_state.ai_errors.get(alert_id)
    if error is not None:
        if error.get("kind") == "config":
            st.error("未配置 AI 服务，请设置环境变量或切换到模拟研判模式。")
        elif error.get("kind") == "network":
            st.error("AI 服务连接失败或超时，请重试。")
        else:
            st.error("AI 返回内容无法解析或不符合格式，请重试。")

    # 操作条常驻在结果之上（研判 → 复核 → 确认，动作始终在视野内）
    _render_triage_actions(alert, state)

    # Y2：结果只在 review/confirmed 展示。分析失败时旧结果已被新一次尝试取代，
    # 继续当作「当前结论」渲染会与错误提示自相矛盾（导出/反馈又已按状态隐藏）。
    result = st.session_state.triage_results.get(alert_id)
    show_result = result is not None and state in (REVIEW, CONFIRMED)
    if result is not None and not show_result:
        st.caption("上次研判结果已失效（本次重研失败）；旧快照可在「🕓 研判历史」中查看。")
    if show_result:
        st.markdown("#### 研判结果（仅供复核参考，最终决策由分析师作出）")
        if st.session_state.provider_mode == "mock":
            st.caption("（模拟研判 — 由 MockProvider 生成，不代表真实模型输出）")

        disposition = result["disposition"]
        st.markdown(
            ui_theme.verdict_html(
                disposition_label=DISPOSITION_LABELS.get(disposition, disposition),
                disposition_tone=DISPOSITION_TONES.get(disposition, "unk"),
                risk=result["risk_level"],
                attack_type=result["attack_type"],
                summary=result["summary"],
                triage_time=_latest_triage_time(alert_id) or "—",
                mode=st.session_state.provider_mode,
                technique_count=len(result.get("attack_techniques") or []),
            ),
            unsafe_allow_html=True,
        )

        # 003：ATT&CK 映射卡片（有映射渲染徽章，未映射按场景占位）
        render_attack_mapping(result, alert)

        # 004：上下文丰富（资产 / 历史行为 / 威胁情报；无 enrichment 时不渲染）
        render_enrichment(result)

        # 证据 / 缺口 / 建议：三张同构卡片（宽屏并列、窄屏堆叠）
        _render_blocks([
            ("证据（直接可见）", result["evidence"], "（无直接证据）", "📌"),
            ("信息缺口 / 推断", result["uncertainties"], "（无明显信息缺口）", "❓"),
            ("处置建议", result["recommendations"], "（无建议）", "💡"),
        ])

        # 导出入口（FR-104/105）：进入此处必为 review/confirmed（show_result 已判定）
        render_export_buttons(alert_id, result)
        # 005 反馈入口（复用同一出口原则，R-505）
        render_feedback_entry(alert, result, _latest_triage_time(alert_id))


def do_triage(alert: dict) -> None:
    """触发研判：pending/FAILED/REVIEW → analyzing → 调用 → review / failed（FR-004/008）。
    按钮回调内同步执行，由 st.spinner 提供加载态；结果在同一轮 rerun 内渲染。"""
    alert_id = alert["alert_id"]
    state = st.session_state.states[alert_id]

    # 研判中防重复触发（FR-004）
    if state == ANALYZING:
        st.warning("研判进行中，请稍候。")
        return

    # 开始前清掉本告警的旧错误：分析态下不该还挂着上一次的失败提示
    st.session_state.ai_errors.pop(alert_id, None)

    try:
        st.session_state.states[alert_id] = transition(state, "start_triage")
        # 与头部展示同源：真实模式配置失效时同样降级为 Mock，不在这里再抛 config 错误
        provider = _create_provider_safe()
        st.session_state.provider_mode = provider.mode
        # 004：传入全部告警供 enrichment 历史行为统计（同来源近期告警数）；
        # 005：传入会话级优化 Prompt 副本（未应用时为 None → 磁盘模板）
        result = run_triage(
            alert,
            provider,
            st.session_state.alerts,
            st.session_state.optimized_prompt,
        )
        st.session_state.triage_results[alert_id] = result
        st.session_state.states[alert_id] = transition(ANALYZING, "triage_success")
        st.session_state.ai_errors.pop(alert_id, None)
        # T114：研判成功钩子——追加历史快照（FR-106，H-1 追加式）
        st.session_state.triage_history = record_history_entry(
            st.session_state.triage_history,
            alert,
            result,
            _next_triage_time(alert_id),
        )
    except (AIError, AIValidationError) as exc:
        _mark_triage_failed(alert_id, exc.kind, str(exc))
    except AlertDataError as exc:
        _mark_triage_failed(alert_id, "config", str(exc))
    except Exception as exc:  # noqa: BLE001 — 兜底：任何未预期异常都不许把状态卡在 analyzing
        # Y3：捕获集过窄会让界面永久停在「研判中…」（按钮 disabled、无重试入口，只能刷新页面）。
        # 这里不是「静默吞异常」：异常类型与消息会写进本告警的错误槽并在界面展示。
        _mark_triage_failed(
            alert_id, "parse", "研判过程异常（{}）: {}".format(type(exc).__name__, exc)
        )


def confirm_triage(alert_id: str) -> None:
    """人工确认：仅 review 可用，已确认幂等（FR-007）。"""
    state = st.session_state.states[alert_id]
    if state not in (REVIEW, CONFIRMED):
        st.warning("仅当研判完成且处于待确认状态时可确认。")
        return
    st.session_state.states[alert_id] = transition(state, "confirm")
    st.session_state.ai_errors.pop(alert_id, None)
    # T114：确认钩子——同步历史最新条目 confirmed=True（FR-106/H-2）
    st.session_state.triage_history = set_history_confirmed(
        st.session_state.triage_history, alert_id
    )


def main() -> None:
    st.set_page_config(
        page_title="AlertCopilot — AI 告警研判",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    try:
        init_session_state()
    except AlertDataError as exc:
        st.error("⚠️ 数据文件缺失或损坏，无法启动：{}".format(exc))
        st.caption("请运行 `python3 scripts/generate_alerts.py` 重新生成数据后刷新页面。")
        st.stop()

    # 主题需在组件之前注入；会话键就绪后才知道当前是深色还是浅色
    ui_theme.inject_theme(st.session_state.theme)

    render_header()

    # 纵向布局：工具栏 → 队列（限高滚动）→ 工作区，全程单列，不再横向分栏
    filtered, groups, coverage = render_pipeline()
    render_alert_list(filtered, groups)

    render_detail()
    render_triage_area()
    render_feedback_panel()
    render_history_panel()

    # 页脚：样本基线说明（FR-103）+ 智能聚合覆盖（004 FR-403）
    st.caption(
        "📊 统计口径：告警总数为过滤后列表条目数（聚合条目计 1）；当前样本基线为原始 30 条告警。"
        "智能聚合覆盖 {grouped}/{considered} 条（启发式，与预埋重复组并存）。".format(**coverage)
    )


if __name__ == "__main__":
    main()
