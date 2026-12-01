"""导出：TriageResult → JSON / Markdown 文件内容（data-model §1 / contracts/export-history.md §1）。

对外 API：
- build_export_json(result) -> str       JSON 文本（ensure_ascii=False, indent=2）
- build_export_markdown(result) -> str   Markdown 文本（8 字段分区）

纯函数：输入校验过的 TriageResult dict，输出文件内容字符串；无 IO、无写盘
（下载由 Streamlit download_button 浏览器端完成，FR-104/105）。
"""

from __future__ import annotations

import json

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


def build_export_json(result: dict) -> str:
    """TriageResult → JSON 文本（契约 §1）。

    与界面展示同源（同一 dict），8 字段全量；ensure_ascii=False 保留中文。
    """
    return json.dumps(result, ensure_ascii=False, indent=2)


def build_export_markdown(result: dict) -> str:
    """TriageResult → Markdown 文本（契约 §1）。

    分区呈现与界面相同的字段：标量字段 + 三个列表字段逐项列出。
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
    return "\n".join(lines).rstrip() + "\n"
