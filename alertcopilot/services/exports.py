"""导出：TriageResult → JSON / Markdown 文件内容（data-model §1 / contracts/export-history.md §1）。

对外 API：
- build_export_json(result) -> str       JSON 文本（ensure_ascii=False, indent=2）
- build_export_markdown(result) -> str   Markdown 文本（8 字段分区）

纯函数：输入校验过的 TriageResult dict，输出文件内容字符串；无 IO、无写盘
（下载由 Streamlit download_button 浏览器端完成，FR-104/105）。
"""

from __future__ import annotations

import json

from .enrichment import asset_importance_label, threat_intel_label

# 导出字段顺序（与界面展示一致，契约 §1；列表字段逐项）
MARKDOWN_HEADERS = {
    "alert_id": "告警 ID",
    "disposition": "行为定性",
    "risk_level": "风险等级",
    "attack_type": "攻击类型",
    "summary": "结论摘要",
}

DISPOSITION_LABELS = {
    "suspicious": "可疑",
    "benign_likely": "倾向良性",
    "insufficient_evidence": "证据不足",
}

LIST_FIELDS = ("evidence", "uncertainties", "recommendations")
LIST_TITLES = {
    "evidence": "证据（直接可见）",
    "uncertainties": "信息缺口 / 推断",
    "recommendations": "处置建议",
}

# 003：ATT&CK 映射分区（FR-308 / contracts/attack-map-display-export-history.md §2.2）
ATTACK_SECTION_TITLE = "ATT&CK 技术映射"
ATTACK_EMPTY_NOTE = "未匹配到已知 ATT&CK 技术。"
CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}

# 004：上下文丰富分区（FR-409 / contracts/enrichment-display-export-history.md §2.2）
ENRICHMENT_SECTION_TITLE = "上下文丰富"


def build_export_json(result: dict) -> str:
    """TriageResult → JSON 文本（契约 §1）。

    与界面展示同源（同一 dict），8 字段全量；ensure_ascii=False 保留中文。
    """
    return json.dumps(result, ensure_ascii=False, indent=2)


def build_export_markdown(result: dict) -> str:
    """TriageResult → Markdown 文本（契约 §1 + 003 §2.2）。

    分区呈现与界面相同的字段：标量字段 + 三个列表字段逐项列出 + ATT&CK 映射分区。
    无 `attack_techniques` 字段（旧结果）按未映射处理，不报错（R-307 兼容）。
    """
    lines: list[str] = ["# 告警研判结果", ""]
    for field, title in MARKDOWN_HEADERS.items():
        value = result.get(field, "")
        if field == "disposition":
            value = DISPOSITION_LABELS.get(value, value)
        lines.append("## {}\n\n{}\n".format(title, value))
    for field in LIST_FIELDS:
        lines.append("## {}\n".format(LIST_TITLES[field]))
        items = result.get(field, []) or []
        if items:
            for item in items:
                lines.append("- {}".format(item))
        else:
            lines.append("（无）")
        lines.append("")
    lines.extend(_attack_map_section(result))
    lines.extend(_enrichment_section(result))
    return "\n".join(lines).rstrip() + "\n"


def _attack_map_section(result: dict) -> list[str]:
    """ATT&CK 映射分区：有映射逐项列出（ID/战术/名称/置信度/说明），无映射给出占位。"""
    lines: list[str] = ["## {}".format(ATTACK_SECTION_TITLE), ""]
    techniques = result.get("attack_techniques") or []
    if not techniques:
        lines.extend([ATTACK_EMPTY_NOTE, ""])
        return lines
    for technique in techniques:
        confidence = technique.get("confidence", "")
        lines.append(
            "- `{}` · {} · {} · 置信度 {}".format(
                technique.get("technique_id", ""),
                technique.get("tactic", ""),
                technique.get("name", ""),
                CONFIDENCE_LABELS.get(confidence, confidence),
            )
        )
        description = technique.get("description")
        if description:
            lines.append("  - {}".format(description))
    lines.append("")
    return lines


def _enrichment_section(result: dict) -> list[str]:
    """上下文丰富分区（004）：三字段逐项列出；无 enrichment 时不渲染该分区（旧结果兼容）。"""
    enrichment = result.get("enrichment") or {}
    if not enrichment:
        return []
    lines: list[str] = ["## {}".format(ENRICHMENT_SECTION_TITLE), ""]
    importance = enrichment.get("asset_importance", "normal")
    note = enrichment.get("asset_importance_note") or ""
    lines.append(
        "- 资产重要性：{}{}".format(
            asset_importance_label(importance), "（{}）".format(note) if note else ""
        )
    )
    activity = enrichment.get("historical_activity") or {}
    lines.append("- 历史行为：{}".format(activity.get("note") or "无历史数据"))
    lines.append(
        "- 威胁情报：{}".format(threat_intel_label(enrichment.get("threat_intel", "unknown")))
    )
    lines.append("")
    return lines
