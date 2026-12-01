# Contract: alerts.json 数据契约

**属于**: specs/001-soc-alert-triage/contracts/ | **关联**: [data-model.md](../data-model.md) §1.1

`data/alerts.json` 由 `scripts/generate_alerts.py` 生成并提交入库。运行时 `services/alert_service.py` 只读该文件。

## JSON 顶层结构

```jsonc
{
  "version": 1,
  "generated_by": "scripts/generate_alerts.py",
  "generated_at": "2026-12-01T00:00:00+08:00",
  "data_source": "simulated",
  "alerts": [
    {
      "alert_id": "ALT-001",
      "alert_name": "SSH 暴力破解",
      "event_time": "2026-12-01 10:30:00",
      "source_ip": "203.0.113.25",
      "target_ip": "10.0.0.10",
      "asset_name": "业务服务器-01",
      "rule_name": "SSH Brute Force Detection",
      "original_severity": "HIGH",
      "raw_log": "ssh: authentication failed for root from 203.0.113.25 (port 22)",
      "context": {
        "failed_count": 12,
        "time_window_min": 5,
        "user_name": "root"
      },
      "scenario": "ssh_bruteforce"
    }
  ]
}
```

## 字段约束（与 data-model §1.1 一致）

- `alert_id`: 唯一，`ALT-` + 3 位数字。
- `original_severity`: ∈ {HIGH, MEDIUM, LOW}。
- `scenario`: ∈ {ssh_bruteforce, anomalous_login, port_scan, normal_login, duplicate}。
- `event_time`: 字符串 `YYYY-MM-DD HH:MM:SS`。
- `context`: 可选；若有，值为 JSON 对象，键值为 string/number/bool。
- 必填字段（见 data-model）：缺失或类型错误 → 加载失败，应用给出明确错误（FR-012）。

## 样本分布（FR-011）

| scenario | 数量 | 示例特征 |
|---|---|---|
| ssh_bruteforce | 6 | 短时间窗内高失败次数 |
| anomalous_login | 5 | 登录地点/设备与历史不一致（虚构） |
| port_scan | 5 | 单一来源扫描多个目标端口 |
| normal_login | 8 | 已知用户/设备的常规登录 |
| duplicate | 6 | 同事件不同规则或重复记录 |

总量固定 30 条（FR-011 区间 20–30 的上限值）。`duplicate` 场景是「同事件不同规则/重复记录」的模拟样本，运行时按独立告警展示，不做合并；生成脚本保证五类分布恒定（6/5/5/8/6），可复现。

## 加载校验（alert_service）

1. 文件不存在 / JSON 解析失败 / 顶层缺 `alerts` → 抛出 `AlertDataError`，界面提示错误（FR-012）。
2. 逐条校验必填字段与枚举；任一失败 → `AlertDataError` 并附字段名。
3. `alert_id` 唯一性断言（I-1）：重复 → `AlertDataError`。

## 变更约定

- 重新生成样本时：修改 `scripts/generate_alerts.py` 后重跑，`version` 保持 1（demo 阶段），`generated_at` 更新。
- 人工修改 `alerts.json` 仅限演示前微调；必须保持字段契约与分布要求。
