"""ui_theme 渲染层单测：HTML 转义与 class/颜色白名单（R2）。

`verdict_html` 的输出由 app.py 以 `unsafe_allow_html=True` 直接渲染，而
`attack_type` / `summary` 来自模型输出（可被 raw_log 内容影响）——属于不可信输入。
转义必须在渲染层完成，否则漏一处即为 HTML 注入缺口。
"""

from __future__ import annotations

from alertcopilot.ui_theme import RISK_VARS, safe_inline_markdown, verdict_html

# 典型的闭合标签 + 事件处理器载荷
PAYLOAD = "</div><img src=x onerror=alert(1)>"


def _card(**overrides) -> str:
    kwargs = dict(
        disposition_label="可疑",
        disposition_tone="warn",
        risk="HIGH",
        attack_type="SSH 暴力破解",
        summary="疑似暴力破解",
        triage_time="2026-12-02 00:00:00",
        mode="mock",
        technique_count=1,
    )
    kwargs.update(overrides)
    return verdict_html(**kwargs)


def test_verdict_html_escapes_model_controlled_fields():
    """attack_type / summary 注入标签时必须被实体化，不得原样进入 HTML。"""
    out = _card(attack_type=PAYLOAD, summary=PAYLOAD)
    assert "<img" not in out
    assert "&lt;img" in out
    assert "onerror=alert" in out  # 文本保留（便于分析师看到异常输出），但不构成标签


def test_verdict_html_escapes_all_text_fields():
    """其余插值位同样转义：定性标签 / 研判时间 / 风险等级都不应成为标签出口。"""
    out = _card(disposition_label="<b>x</b>", triage_time="<i>t</i>", risk="HIGH<script>")
    assert "<b>x</b>" not in out
    assert "<i>t</i>" not in out
    assert "<script>" not in out
    assert "&lt;b&gt;" in out


def test_verdict_html_tone_is_whitelisted():
    """tone 用于拼接 class 名，非法值必须回落 unk，不能把任意字符串拼进 class。"""
    out = _card(disposition_tone="warn evil")
    assert "tone-unk" in out
    assert "tone-warn evil" not in out


def test_verdict_html_risk_color_uses_css_var_and_unknown_fallback():
    """风险色只走 CSS 变量；未知等级回落 --unk（否则浅色主题对比度失效）。"""
    assert RISK_VARS["HIGH"] == "var(--high)"
    assert "var(--high)" in _card(risk="HIGH")
    assert "var(--unk)" in _card(risk="SEVERE")


# ── Y5：模型文本降级 ──


def test_safe_inline_markdown_strips_images_and_links():
    """图片/链接语法应被剥离，只保留文字——避免浏览器加载外部资源或跳转外站。"""
    raw = "见 ![t](http://evil.example/p.png) 与 [文档](http://evil.example)"
    out = safe_inline_markdown(raw)
    assert "http" not in out
    assert "见 t 与 文档" in out
    assert "<img" not in out


def test_safe_inline_markdown_escapes_html():
    assert safe_inline_markdown("<b>x</b>") == "&lt;b&gt;x&lt;/b&gt;"
