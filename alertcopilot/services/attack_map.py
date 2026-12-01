"""MITRE ATT&CK 技术映射：内置精简目录 + 查询 + 宽松规范化（003 / R-302 / R-305 / R-308）。

对外 API：
- ATTACK_TECHNIQUES              内置精简目录（静态只读，覆盖固定样本 5 类场景）
- normalize_technique_id(raw)    ID 规范化（大小写 / 空格 / 补零）；无法规范化返回 None
- by_id(technique_id)            按 ID 查目录，不存在返回 None（不抛异常）
- suggest_for(scenario)          按场景推荐技术列表，无匹配返回 []
- normalize_techniques(raw)      模型输出 → 规范化映射列表（宽松：非法条目丢弃，不抛异常）

约束（spec 003 / R-301）：
- 目录为静态数据，查询为纯函数：无 IO、无副作用、查询失败返回 None/[] 而非抛异常（R-308）
- 规范化是「增强字段」的宽松防线：任何异常输入降级为「未映射」，MUST NOT 导致研判失败
- 核心字段（disposition/risk_level/...）的严格校验仍在 ai_provider.validate_triage_result，本模块不触碰
"""

from __future__ import annotations

import re
from typing import Final

# 置信度枚举（R-304：模型自评，与 risk_level 语义分离）
VALID_CONFIDENCES: Final = ("high", "medium", "low")
DEFAULT_CONFIDENCE: Final = "medium"

# 置信度展示名（单一来源：app 映射卡片与 exports Markdown 共用，勿再各定义一份）
CONFIDENCE_LABELS: Final[dict[str, str]] = {"high": "高", "medium": "中", "low": "低"}

# 技术 ID 规范化正则：T + 1~4 位数字 + 可选 . + 1~3 位数字
_ID_PATTERN: Final = re.compile(r"^T(\d{1,4})(?:\.(\d{1,3}))?$")


# ── 内置精简 ATT&CK 目录（A-1 唯一 + 已规范化；A-2 静态只读）──
# description 为项目自撰的中文说明（基于 ATT&CK 官方定义整理），url 指向官方页面。
ATTACK_TECHNIQUES: Final[dict[str, dict[str, str]]] = {
    "T1110": {
        "technique_id": "T1110",
        "tactic": "Credential Access",
        "name": "Brute Force",
        "description": (
            "攻击者通过反复尝试口令来获取账号访问权限（基于 ATT&CK 官方定义整理）。"
            "常见于 SSH / RDP / 数据库等暴露的认证入口，表现为短时间内大量认证失败。"
        ),
        "url": "https://attack.mitre.org/techniques/T1110/",
    },
    "T1110.001": {
        "technique_id": "T1110.001",
        "tactic": "Credential Access",
        "name": "Password Guessing",
        "description": (
            "在无口令字典先验的情况下逐个猜测常见/弱口令，通常配合用户名列表进行（基于 ATT&CK 官方定义整理）。"
            "认证日志中体现为同一来源对多个账号的连续失败尝试。"
        ),
        "url": "https://attack.mitre.org/techniques/T1110/001/",
    },
    "T1110.003": {
        "technique_id": "T1110.003",
        "tactic": "Credential Access",
        "name": "Password Spraying",
        "description": (
            "用少量常见口令轮询大量账号，规避账号锁定策略（基于 ATT&CK 官方定义整理）。"
            "特征是失败次数分散、单账号低频，但源地址或时间窗集中。"
        ),
        "url": "https://attack.mitre.org/techniques/T1110/003/",
    },
    "T1078": {
        "technique_id": "T1078",
        "tactic": "Initial Access",
        "name": "Valid Accounts",
        "description": (
            "攻击者使用合法账号凭据（窃取或默认凭据）登录，规避异常进程/文件类检测（基于 ATT&CK 官方定义整理）。"
            "表现为地点、设备或时间与历史基线不一致的登录。"
        ),
        "url": "https://attack.mitre.org/techniques/T1078/",
    },
    "T1078.001": {
        "technique_id": "T1078.001",
        "tactic": "Initial Access",
        "name": "Default Accounts",
        "description": (
            "利用设备或应用出厂/安装时的默认账号口令登录（基于 ATT&CK 官方定义整理）。"
            "若默认凭据未修改，攻击者无需破解即可获得访问权限。"
        ),
        "url": "https://attack.mitre.org/techniques/T1078/001/",
    },
    "T1078.004": {
        "technique_id": "T1078.004",
        "tactic": "Initial Access",
        "name": "Cloud Accounts",
        "description": (
            "使用云环境中的合法账号（含被窃取凭据）访问云资源（基于 ATT&CK 官方定义整理）。"
            "常规登录若特征合规，通常不构成攻击行为。"
        ),
        "url": "https://attack.mitre.org/techniques/T1078/004/",
    },
    "T1046": {
        "technique_id": "T1046",
        "tactic": "Discovery",
        "name": "Network Service Discovery",
        "description": (
            "攻击者扫描目标网络以发现可达主机与开放服务，为后续利用做准备（基于 ATT&CK 官方定义整理）。"
            "表现为单一来源在短时间窗内探测多个端口。"
        ),
        "url": "https://attack.mitre.org/techniques/T1046/",
    },
    "T1595": {
        "technique_id": "T1595",
        "tactic": "Reconnaissance",
        "name": "Active Scanning",
        "description": (
            "攻击者主动扫描目标资产（端口/服务/应用）收集可用于攻击的信息（基于 ATT&CK 官方定义整理）。"
            "属侦察阶段，本身危害有限但常为入侵前兆。"
        ),
        "url": "https://attack.mitre.org/techniques/T1595/",
    },
}

# 固定样本场景 → 推荐技术（契约 attack-map-normalize.md §1.2）
# normal_login / duplicate 显式返回空：良性不硬映射、重复告警不单独映射（spec Edge Case）
SCENARIO_TECHNIQUES: Final[dict[str, tuple[str, ...]]] = {
    "ssh_bruteforce": ("T1110", "T1110.001"),
    "anomalous_login": ("T1078", "T1078.001"),
    "port_scan": ("T1046",),
    "normal_login": (),
    "duplicate": (),
}


def normalize_technique_id(raw: object) -> str | None:
    """技术 ID 规范化：去空白 + 大写 + 主编号补零到 4 位 + 子编号补零到 3 位。

    `t1110` → `T1110`；`T1110.1` → `T1110.001`；`T 1110` → `T1110`；
    无法识别（非字符串 / 空 / 非法格式）返回 None，不抛异常（R-308）。
    """
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().upper().replace(" ", "")
    match = _ID_PATTERN.match(cleaned)
    if match is None:
        return None
    main = match.group(1).zfill(4)
    sub = match.group(2)
    if sub is None:
        return "T{}".format(main)
    return "T{}.{}".format(main, sub.zfill(3))


def by_id(technique_id: object) -> dict | None:
    """按技术 ID 查目录（入参先规范化）；不存在或无法规范化返回 None（R-308）。

    返回目录条目的浅拷贝，防止调用方修改静态目录（A-2）。
    """
    normalized = normalize_technique_id(technique_id)
    if normalized is None:
        return None
    technique = ATTACK_TECHNIQUES.get(normalized)
    return dict(technique) if technique is not None else None


def suggest_for(scenario: object) -> list[dict]:
    """按固定样本场景推荐技术列表；未知场景 / 非字符串返回 []（契约 §1.2）。"""
    if not isinstance(scenario, str):
        return []
    technique_ids = SCENARIO_TECHNIQUES.get(scenario.strip(), ())
    techniques: list[dict] = []
    for technique_id in technique_ids:
        technique = by_id(technique_id)
        if technique is not None:
            techniques.append(technique)
    return techniques


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _normalize_confidence(value: object) -> str | None:
    """confidence 规范化：缺失/空白 → medium 兜底；非法值 → None（该条丢弃）。"""
    if value is None:
        return DEFAULT_CONFIDENCE
    if not isinstance(value, str):
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return DEFAULT_CONFIDENCE
    return cleaned if cleaned in VALID_CONFIDENCES else None


def normalize_techniques(raw: object) -> list[dict]:
    """模型输出的 `attack_techniques` → 规范化映射列表（宽松、确定性、纯函数）。

    任何非法情形都降级为「丢弃该条」，MUST NOT 抛异常（R-301 / R-305）：
    - 非数组（dict/str/int/None）→ []
    - 元素非 dict / 缺 technique_id / 未知 ID / 缺 tactic / 缺 name / confidence 非法 → 丢弃该条
    - confidence 缺失 → medium 兜底；description 缺失 → 从目录补全
    输出元素字段固定为 technique_id / tactic / name / confidence / description（保序，M-1）。
    """
    if not isinstance(raw, list):
        return []

    mappings: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        technique_id = normalize_technique_id(item.get("technique_id"))
        if technique_id is None:
            continue
        technique = ATTACK_TECHNIQUES.get(technique_id)
        if technique is None:  # 目录外 ID：过滤该条，保留其余（R-305）
            continue
        tactic = item.get("tactic")
        name = item.get("name")
        if not _non_empty_str(tactic) or not _non_empty_str(name):
            continue
        confidence = _normalize_confidence(item.get("confidence"))
        if confidence is None:
            continue
        description = item.get("description")
        if not _non_empty_str(description):
            description = technique["description"]
        mappings.append(
            {
                "technique_id": technique_id,
                "tactic": tactic.strip(),
                "name": name.strip(),
                "confidence": confidence,
                "description": description.strip(),
            }
        )
    return mappings
