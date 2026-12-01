"""界面主题层：设计令牌 + Streamlit DOM 覆盖样式（移植 design/src/app.css）。

设计约束（不可违反）：
- 只改视觉，不改控件类型与文案 —— 281 个 pytest + AppTest 冒烟 + scripts/e2e 均依赖
  `st.radio` 顺序、按钮 label、`状态 **已确认**` 等文本。
- 零新增依赖：仅注入 <style>，不引入前端构建链。
- 队列风险色条按选项序号生成 CSS（st.radio 的每个选项是
  `stRadioGroup > div:nth-child(n) > label[stRadioOption]`），保证 widget 语义不变。

令牌来源：design/DESIGN-SPEC.md §3
"""

from __future__ import annotations

import html
import re

import streamlit as st

# 与 app.py 的风险配色同源（红=高危 / 橙=中 / 绿=低），此处供 CSS 与色条复用
RISK_COLORS = {
    "HIGH": "#FF5560",
    "MEDIUM": "#FFB224",
    "LOW": "#2FCB8D",
    "UNKNOWN": "#7C8A9C",
}

# 语义色一律走 CSS 变量：内联 hex 在浅色主题下会失去对比度
RISK_VARS = {
    "HIGH": "var(--high)",
    "MEDIUM": "var(--med)",
    "LOW": "var(--low)",
    "UNKNOWN": "var(--unk)",
}

# 图片/链接语法：`![alt](url)` 与 `[text](url)`——用于把模型文本降级为纯文本（Y5）
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")

_TOKENS = """
:root{
  --ac:#3E8BFF; --ac-soft:rgba(62,139,255,.13); --ac-line:rgba(62,139,255,.42);
  --bg:#0A0D13; --bg-elev:#0E131C; --sunken:#0C1119;
  --surface:#121924; --surface-2:#182130; --hover:rgba(255,255,255,.04);
  --line:#212C3B; --line-soft:#1A2431; --line-strong:#2C3A4D;
  --text:#E9EFF8; --text-2:#93A2B7; --text-3:#7A8A9D;
  --high:#FF5560; --high-soft:rgba(255,85,96,.13);
  --med:#FFB224; --med-soft:rgba(255,178,36,.13);
  --low:#2FCB8D; --low-soft:rgba(47,203,141,.12);
  --unk:#7C8A9C; --unk-soft:rgba(124,138,156,.12);
  --tech:#A98BFA; --tech-soft:rgba(169,139,250,.12); --tech-line:rgba(169,139,250,.34);
  --ok:#2FCB8D; --warn:#FFB224; --danger:#FF5560;
  --sans:"Inter","PingFang SC","Hiragino Sans GB","Microsoft YaHei",system-ui,sans-serif;
  --mono:"JetBrains Mono",ui-monospace,"SF Mono",Menlo,Consolas,monospace;
  --ease:cubic-bezier(.22,.61,.36,1);
}
"""

# ── 浅色主题：只换令牌，组件样式全部复用 ──
_LIGHT = """
:root{
  --bg:#F5F7FB; --bg-elev:#FFFFFF; --sunken:#EFF3F8;
  --surface:#FFFFFF; --surface-2:#F4F7FB; --hover:rgba(15,27,45,.045);
  --line:#DDE4EE; --line-soft:#EAEFF6; --line-strong:#C6D0DE;
  --text:#0F1B2D; --text-2:#4E5B70; --text-3:#6A7888;
  --high:#C62828; --high-soft:rgba(198,40,40,.07);
  --med:#B45309; --med-soft:rgba(180,83,9,.08);
  --low:#0B7A4B; --low-soft:rgba(11,122,75,.07);
  --unk:#5B6877; --unk-soft:rgba(91,104,119,.09);
  --tech:#5B3DC8; --tech-soft:rgba(91,61,200,.07); --tech-line:rgba(91,61,200,.24);
  --ac:#2563EB; --ac-soft:rgba(37,99,235,.07); --ac-line:rgba(37,99,235,.28);
  --ok:#0B7A4B; --warn:#B45309; --danger:#C62828;
}
"""

_BASE = """
/* ── 画布 ── */
.stApp,[data-testid="stAppViewContainer"]{background:var(--bg);color:var(--text);}
/* ⚠️ stHeader 是覆盖在页面顶部的透明层，默认会拦截点击。
   主题按钮移到右上角后正好落在它下面，不置 pointer-events:none 就点不到。 */
[data-testid="stHeader"]{background:transparent;height:0;pointer-events:none;}
[data-testid="stHeader"]>div{display:none;}
[data-testid="stMainBlockContainer"]{padding:8px 20px 56px !important;max-width:1440px !important;margin:0 auto;}
[data-testid="stMain"]{background:var(--bg);}
section.main > div{max-width:100%;}
html,body{font-family:var(--sans);}
a{color:var(--ac);}
::selection{background:var(--ac-soft);}

/* ── 排版 ── */
h1,h2,h3,h4,h5{color:var(--text);font-family:var(--sans);letter-spacing:-.015em;}
h1{font-size:19px !important;font-weight:640 !important;padding:0 !important;margin:0 !important;}
h2{font-size:15px !important;font-weight:600 !important;}
h3,[data-testid="stHeading"] h3{
  font-size:12.5px !important;font-weight:600 !important;color:var(--text) !important;
  letter-spacing:0;margin:22px 0 14px 0 !important;padding:0 0 9px 0;
  border-bottom:1px solid var(--line);display:flex;align-items:center;gap:7px;
}
[data-testid="stVerticalBlock"]>div:first-child h3,[data-testid="stVerticalBlock"]>div:first-child [data-testid="stHeading"] h3{
  margin-top:4px !important;
}
h4{font-size:11px !important;font-weight:600 !important;letter-spacing:.06em;
  text-transform:uppercase;color:var(--text-3) !important;margin:10px 0 6px !important;}
p,li{color:var(--text-2);font-size:13px;line-height:1.6;}
[data-testid="stMarkdownContainer"] p{margin-bottom:.45em;}
[data-testid="stCaptionContainer"] p,.stCaption p{font-size:11.5px !important;color:var(--text-3) !important;line-height:1.55;}
strong{color:var(--text);font-weight:600;}
code{font-family:var(--mono);font-size:.88em;background:var(--surface-2);color:var(--text);
  border:1px solid var(--line);border-radius:4px;padding:1px 5px;}

/* ── 竖向节奏：压缩 Streamlit 默认的 1rem 间隙 ── */
[data-testid="stVerticalBlock"]{gap:.7rem;}
[data-testid="stHorizontalBlock"]{gap:.9rem;}

/* ── 指标：压成统计条 ── */
[data-testid="stMetric"]{background:transparent;border:0;border-left:1px solid var(--line);
  border-radius:0;padding:1px 0 1px 18px;min-height:0;}
[data-testid="stMetricLabel"] p{font-size:10px !important;letter-spacing:.06em;
  text-transform:uppercase;color:var(--text-3) !important;font-weight:500;}
[data-testid="stMetricValue"]{font-family:var(--mono);font-size:18px !important;
  font-weight:600;color:var(--text);line-height:1.35;}
/* 工具栏卡片：筛选与统计共享一个边框，两者之间的空白变成卡内留白而非两块浮空 */
.st-key-toolbar{background:var(--surface);border:1px solid var(--line);border-radius:10px;
  padding:9px 16px !important;}
.st-key-toolbar [data-testid="stVerticalBlock"]{gap:.35rem;}
.st-key-toolbar [data-testid="stHorizontalBlock"]{align-items:center;}
/* 主题按钮是图标按钮：收窄内边距，窄屏下 emoji 才不会被省略号吃掉 */
/* 主题按钮：高度对齐品牌块（44px），横向容器的高度随之取 44，
   状态胶囊与按钮的中线才与品牌一致。视觉上做成无边框图标，避免 44px 的粗按钮。 */
.st-key-theme_toggle button{
  height:44px !important;min-height:44px !important;width:42px;
  padding:0 !important;justify-content:center;font-size:15px;
  background:transparent !important;border:0 !important;color:var(--text-2) !important;
  border-radius:8px !important;
}
.st-key-theme_toggle button:hover{background:var(--surface-2) !important;}

/* ── 按钮 ── */
[data-testid="stButton"]>button,[data-testid="stDownloadButton"]>button{
  border-radius:6px;border:1px solid var(--line);background:var(--surface-2);
  color:var(--text-2);font-size:12px;font-weight:500;min-height:28px;padding:2px 11px;
  transition:color .15s var(--ease),border-color .15s var(--ease),background .15s var(--ease);
  box-shadow:none;line-height:1.4;
}
/* 聚合展开/折叠、组内「查看」等次级动作：弱化成幽灵按钮，不与研判 CTA 抢注意力。
   ⚠️ 必须 !important：Streamlit 的 emotion 类在运行时注入，优先级压过普通选择器，
   否则浅色主题下按钮仍沿用深色底（实测 rgb(14,18,27)）。 */
[data-testid="stBaseButton-secondary"]{
  background:transparent !important;border:1px solid var(--line) !important;
  color:var(--text-2) !important;
}
[data-testid="stBaseButton-secondary"]:hover{
  background:var(--surface-2) !important;border-color:var(--line-strong) !important;
  color:var(--text) !important;
}
[data-testid="stButton"]>button:hover,[data-testid="stDownloadButton"]>button:hover{
  color:var(--text);border-color:var(--line-strong);background:var(--surface-2);
}
[data-testid="stButton"]>button:focus-visible{
  outline:2px solid var(--ac);outline-offset:2px;
}
[data-testid="stButton"]>button p,[data-testid="stDownloadButton"]>button p{color:inherit !important;}
[data-testid="stBaseButton-primary"]{
  background:var(--ac) !important;border-color:transparent !important;color:#fff !important;
  box-shadow:0 1px 0 rgba(255,255,255,.12) inset,0 4px 12px -6px var(--ac) !important;
}
[data-testid="stBaseButton-primary"] p{color:#fff !important;font-weight:600;}
[data-testid="stBaseButton-primary"]:hover{background:#5A9CFF !important;color:#fff !important;}
[data-testid="stButton"]>button:disabled{opacity:.45;}

/* ── 提示条 ── */
[data-testid="stAlert"]{border-radius:8px;border:1px solid var(--line);
  background:var(--surface);padding:9px 12px;}
[data-testid="stAlert"] p{font-size:12px;margin:0;color:var(--text-2);}
[data-testid="stAlert"] svg{color:var(--text-3);}

/* ── 折叠区 ── */
[data-testid="stExpander"]{border:1px solid var(--line) !important;border-radius:8px !important;
  background:var(--surface);overflow:hidden;}
[data-testid="stExpander"] summary{padding:8px 12px !important;font-size:12.5px;color:var(--text-2);}
[data-testid="stExpander"] summary:hover{background:var(--hover);color:var(--text);}
[data-testid="stExpander"] summary p{font-size:12.5px !important;color:inherit !important;margin:0;}
[data-testid="stExpanderDetails"],[data-testid="stExpander"] [role="region"]{padding:2px 12px 10px;}

/* ── 代码 / JSON ── */
pre{background:var(--sunken) !important;border:1px solid var(--line-soft) !important;
  border-radius:6px !important;font-family:var(--mono) !important;padding:9px 12px !important;}
pre code{background:none !important;border:0;color:var(--text-2) !important;font-size:11.5px !important;}
[data-testid="stCode"]{background:transparent;}
/* 元素悬浮工具条（代码块的「复制」按钮等）：Streamlit 默认深色实心块，
   浅色主题下像贴在白卡片上的补丁。统一走令牌，图标颜色跟随文字色。 */
[data-testid="stBaseButton-elementToolbar"]{
  background:var(--surface) !important;border:1px solid var(--line) !important;
  color:var(--text-2) !important;
}
[data-testid="stBaseButton-elementToolbar"]:hover{
  background:var(--surface-2) !important;color:var(--text) !important;
}
[data-testid="stBaseButton-elementToolbar"] svg{color:inherit !important;}
/* 工具条容器本身是 Streamlit 的深色胶囊（无 testid，只能用结构定位）；
   浅色主题下它会从按钮边缘露出来，成为白卡片上的一块深色补丁。 */
div:has(> [data-testid="stElementToolbarButton"]){background:transparent !important;box-shadow:none !important;}

/* ── 输入 ── */
[data-testid="stTextInput"] input{background:var(--sunken);color:var(--text);
  border:1px solid var(--line);border-radius:6px;font-size:12.5px;}
[data-testid="stTextInput"] input:focus{border-color:var(--ac-line);box-shadow:0 0 0 3px var(--ac-soft);}
[data-testid="stWidgetLabel"] p{font-size:12px !important;color:var(--text-2) !important;}
"""

_RADIO = """
/* ── 筛选器 → 分段控件 ── */
[data-testid="stRadioGroup"][aria-orientation="horizontal"]{
  display:inline-flex !important;gap:2px;padding:3px;width:auto;
  background:var(--sunken);border:1px solid var(--line);border-radius:8px;
}
[data-testid="stRadioGroup"][aria-orientation="horizontal"]>div{border-radius:6px;}
[data-testid="stRadioGroup"][aria-orientation="horizontal"] label[data-testid="stRadioOption"]{
  padding:3px 12px;border-radius:6px;min-height:26px;
}
/* 分段控件不保留原生圆点：选中态由底色 + 主色文字表达 */
[data-testid="stRadioGroup"][aria-orientation="horizontal"] label[data-testid="stRadioOption"]>div>div:first-child{
  display:none !important;
}
[data-testid="stRadioGroup"][aria-orientation="horizontal"] label[data-testid="stRadioOption"]>div{
  justify-content:center;
}
[data-testid="stRadioGroup"][aria-orientation="horizontal"]>div[data-selected="true"] label{
  background:var(--surface-2);box-shadow:0 1px 2px rgba(0,0,0,.3);
}
[data-testid="stRadioGroup"][aria-orientation="horizontal"]>div[data-selected="true"] p{
  color:var(--ac) !important;font-weight:600;
}

/* ── 告警队列 → 行列表 ── */
/* ⚠️ stElementContainer 默认 fit-content（实测 196px），必须按 widget key 撑满列宽，
   否则 nowrap 的选项文本会溢出到右侧状态列。 */
.st-key-alert_selector{width:100% !important;max-width:100% !important;}
[data-testid="stRadio"]{width:100%;}
[data-testid="stRadioGroup"][aria-orientation="vertical"]{
  gap:0 !important;width:100% !important;max-width:100%;display:flex;flex-direction:column;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"]>div{
  border-radius:6px;position:relative;width:100%;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"]>div:hover{background:var(--hover);}
[data-testid="stRadioGroup"][aria-orientation="vertical"]>div[data-selected="true"]{
  background:var(--ac-soft);box-shadow:inset 0 0 0 1px var(--ac-line);
}
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"]{
  position:relative;display:flex;align-items:center;
  width:100% !important;box-sizing:border-box;
  height:32px;min-height:32px;padding:0 8px 0 13px !important;cursor:pointer;
}
/* 风险色条（按序号由 queue_row_css 注入背景色） */
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"]::before{
  content:"";position:absolute;left:0;top:7px;bottom:7px;width:3px;
  border-radius:0 2px 2px 0;background:var(--row-risk,transparent);
}
/* 隐藏原生圆点：行高亮 + 左侧色条已足够表达选中态 */
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"]>div>div:first-child{
  display:none !important;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"]>div{
  display:flex;align-items:center;width:100%;min-width:0;gap:0;overflow:hidden;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"]>div>div:last-child{
  min-width:0;flex:1;overflow:hidden;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"] label[data-testid="stRadioOption"] p{
  font-size:13px !important;color:var(--text) !important;margin:0 !important;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:1.3;
}
[data-testid="stRadioGroup"][aria-orientation="vertical"]>div[data-selected="true"] p{
  font-weight:600;
}
"""

_QUEUE_META = """
/* ── 队列表容器：限高滚动，边框即「表」的边界 ── */
.st-key-queue_pane{
  border:1px solid var(--line);border-radius:10px;background:var(--surface);
  padding:4px 10px !important;
}
.st-key-queue_pane [data-testid="stVerticalBlock"]{gap:0;}
.st-key-queue_pane [data-testid="stHorizontalBlock"]{gap:14px;}

/* ── 队列右列：IP / 等级 / 状态（与左侧选项 32px 同高，合成一张表） ── */
.st-key-queue_meta [data-testid="stMarkdownContainer"]{padding:0 !important;}
.st-key-queue_meta [data-testid="stMarkdownContainer"] p{
  height:32px;line-height:32px;margin:0 !important;padding:0 8px;
  font-family:var(--mono);font-size:11px !important;color:var(--text-3) !important;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
}
.st-key-queue_meta [data-testid="stMarkdownContainer"] p strong{
  font-family:var(--sans);font-size:11px;font-weight:600;color:var(--text-2) !important;
}
.st-key-queue_meta [data-testid="stMarkdownContainer"] p span[style]{font-weight:600;}
"""

_HEADER = """
.ac-rule{height:1px;background:var(--line);margin:12px 0 9px;}
.ac-note{font-size:11.5px;line-height:1.6;color:var(--text-3);margin:0 0 16px;}

/* ── 头部横排：品牌 / 状态胶囊 / 主题按钮同处一个 flex 行，天然共行居中 ── */
/* 横向容器的高度会被压到最高子项（按钮 30px），品牌块 44px 因此被截断。
   显式给高度 + center，三者才能共用同一条中线。标题设为单行省略，高度稳定。 */
.st-key-headrow{width:100%;align-items:center;}
/* 容器内容框比行顶低 8px（Streamlit 容器内边距），品牌与胶囊同处其中因而一致；
   按钮是按行顶对齐的，需补同样的偏移才能与它们共用中线。 */
.st-key-theme_toggle{transform:translateY(8px);}
.st-key-headrow [data-testid="stElementContainer"]:first-child{flex:1 1 auto;min-width:0;}
.ac-brand{display:flex;align-items:center;gap:12px;min-width:0;}
.ac-brand .tt{min-width:0;}
.ac-brand .tt span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.ac-pills{display:flex;align-items:center;gap:6px;white-space:nowrap;}
.ac-brand .brand{width:32px;height:32px;border-radius:9px;display:grid;place-items:center;
  background:linear-gradient(145deg,var(--ac),#7C4DFF);box-shadow:0 4px 14px -6px var(--ac);flex:none;}
.ac-brand .brand svg{width:18px;height:18px;stroke:#fff;fill:none;stroke-width:1.9;
  stroke-linecap:round;stroke-linejoin:round;}
.ac-brand .tt{min-width:0;}
.ac-brand .tt b{display:block;font-size:16px;font-weight:640;letter-spacing:-.015em;color:var(--text);}
.ac-brand .tt span{font-size:11.5px;color:var(--text-3);}
.ac-pill{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;
  font-size:11px;font-weight:500;border:1px solid var(--line);background:var(--surface-2);color:var(--text-2);}
.ac-pill.info{color:var(--ac);background:var(--ac-soft);border-color:var(--ac-line);}
.ac-pill.warn{color:var(--warn);background:var(--med-soft);border-color:rgba(255,178,36,.32);}
.ac-pill.ok{color:var(--ok);background:var(--low-soft);border-color:rgba(47,203,141,.3);}
.ac-pill::before{content:"";width:5px;height:5px;border-radius:50%;background:currentColor;}
"""

_CARDS = """
/* ── 结论卡 ── */
.ac-verdict{position:relative;border:1px solid var(--line);border-radius:10px;padding:13px 16px;
  background:linear-gradient(180deg,var(--surface-2),var(--surface));overflow:hidden;}
.ac-verdict::before{content:"";position:absolute;inset:0 auto 0 0;width:4px;background:var(--sev,var(--unk));}
.ac-verdict .top{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;}
.ac-verdict .cell{padding-right:18px;min-width:0;}
.ac-verdict .cell+.cell{border-left:1px solid var(--line);padding-left:18px;}
.ac-verdict .cell .l{font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--text-3);}
.ac-verdict .cell .v{font-size:20px;font-weight:640;line-height:1.25;letter-spacing:-.02em;margin-top:1px;
  overflow-wrap:break-word;}
.ac-verdict .cell .v.mono{font-family:var(--mono);font-size:18px;color:var(--sev);letter-spacing:.02em;}
.ac-verdict .sum{margin:11px 0 0;padding-top:10px;border-top:1px solid var(--line-soft);
  font-size:13.5px;line-height:1.65;color:var(--text);max-width:86ch;}
.ac-verdict .meta{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px;}

/* ── ATT&CK 技术行 ── */
.ac-tech{display:flex;align-items:center;gap:9px;padding:7px 10px;margin-bottom:5px;
  border:1px solid var(--line);border-radius:6px;background:var(--surface);}
.ac-tech .id{font-family:var(--mono);font-size:11px;font-weight:600;color:var(--tech);
  background:var(--tech-soft);border:1px solid var(--tech-line);border-radius:4px;padding:1px 5px;}
.ac-tech .nm{font-size:12.5px;font-weight:550;color:var(--text);}
.ac-tech .tc{font-family:var(--mono);font-size:11px;color:var(--text-3);}
.ac-tech .cf{margin-left:auto;font-size:10.5px;color:var(--text-3);white-space:nowrap;
  display:inline-flex;align-items:center;gap:5px;}
.ac-tech .dots{display:inline-flex;gap:2px;}
.ac-tech .dots i{width:4px;height:4px;border-radius:50%;background:var(--line-strong);}
.ac-tech .dots i.on{background:var(--tech);}

/* ── 三段区块卡片 ── */
.ac-block{border:1px solid var(--line);border-radius:8px;background:var(--surface);
  padding:10px 13px;}
.ac-block .h{font-size:11.5px;font-weight:600;color:var(--text);display:flex;gap:6px;
  align-items:center;margin-bottom:2px;padding-bottom:9px;border-bottom:1px solid var(--line);}
.ac-block .h .n{font-family:var(--mono);font-size:10px;color:var(--text-3);
  background:var(--surface-2);border:1px solid var(--line);border-radius:3px;padding:0 4px;}
.ac-block ul{margin:0;padding-left:2px;list-style:none;}
.ac-block li{font-size:12.5px;line-height:1.6;color:var(--text-2);padding:7px 0 7px 16px;position:relative;}
.ac-block li:first-child{padding-top:9px;}
.ac-block li+li{border-top:1px solid var(--line-soft);}
.ac-block li::before{content:"";position:absolute;left:2px;top:14px;width:4px;height:4px;
  border-radius:50%;background:var(--line-strong);}
.ac-block li:first-child::before{top:16px;}

/* ── 详情键值：自适应网格（宽屏 4~5 列，窄屏自动折行） ── */
.ac-kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
  gap:9px 20px;margin-bottom:4px;}
.ac-kv .k{font-size:10.5px;letter-spacing:.05em;text-transform:uppercase;color:var(--text-3);}
.ac-kv .v{font-family:var(--mono);font-size:12px;color:var(--text);
  overflow-wrap:break-word;word-break:normal;margin-top:1px;}

/* ── 三段区块：自适应网格（>900 三列，中等两列，窄屏单列） ── */
.ac-blocks{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));
  gap:10px;align-items:stretch;}
.ac-blocks>.ac-block{min-width:0;height:100%;overflow-wrap:anywhere;}

/* ── 聚合组展开态：缩进明细表（左竖线表明归属） ── */
[class*="st-key-group_detail_"]{
  border-left:2px solid var(--ac-line);
  padding:8px 0 8px 14px !important;
  margin-top:8px;
}
[class*="st-key-group_detail_"] [data-testid="stVerticalBlock"]{gap:.3rem;}
.ac-ghead{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:600;color:var(--text);}
.ac-ghead span{font-family:var(--mono);font-size:10px;font-weight:500;color:var(--text-3);
  background:var(--surface-2);border:1px solid var(--line);border-radius:3px;padding:0 5px;}
.ac-grow{display:flex;align-items:center;gap:10px;height:28px;
  font-size:12.5px;color:var(--text-2);white-space:nowrap;overflow:hidden;}
.ac-grow .nm{color:var(--text);font-weight:550;max-width:32%;overflow:hidden;text-overflow:ellipsis;}
.ac-grow .id,.ac-grow .ip,.ac-grow .tm{font-family:var(--mono);font-size:11.5px;color:var(--text-3);}
.ac-grow .sev{font-family:var(--mono);font-size:11px;font-weight:600;}
.ac-grow .st{margin-left:6px;font-size:11px;color:var(--text-3);}

/* ── 结果卡片之间的呼吸 ── */
.ac-verdict{margin-bottom:6px;}
.ac-blocks{margin-bottom:4px;}

/* ── 详情小标题（原始日志 / 上下文） ── */
.ac-sub{font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--text-3);
  font-weight:600;margin:16px 0 8px;}

/* ── 上下文 chip 行（替代 st.json 树） ── */
.ac-ctxrow{display:flex;flex-wrap:wrap;gap:6px;margin-top:2px;}
.ac-ctx{display:inline-flex;align-items:baseline;gap:6px;padding:5px 9px;border-radius:5px;
  background:var(--surface);border:1px solid var(--line);font-size:11.5px;color:var(--text);}
.ac-ctx b{font-family:var(--mono);font-size:10.5px;font-weight:500;color:var(--text-3);}

/* ── JSON 视图压紧：默认行距过大，5 行就吃掉 150px ── */
[data-testid="stJson"]{background:var(--sunken) !important;border:1px solid var(--line-soft) !important;
  border-radius:6px !important;padding:6px 8px !important;margin-top:2px;}
[data-testid="stJson"] *{font-family:var(--mono) !important;font-size:11.5px !important;
  line-height:1.55 !important;}


/* ── 风险 / 定性语义色（随主题切换） ── */
.sev-tag{font-family:var(--mono);font-size:11px;font-weight:600;}
.sev-tag.s-HIGH{color:var(--high);}
.sev-tag.s-MEDIUM{color:var(--med);}
.sev-tag.s-LOW{color:var(--low);}
.sev-tag.s-UNKNOWN{color:var(--unk);}
.tone-warn{color:var(--warn);}
.tone-ok{color:var(--ok);}
.tone-unk{color:var(--unk);}

/* ── 空状态 ── */
.ac-empty{display:flex;align-items:center;gap:12px;padding:18px 16px;
  border:1px dashed var(--line-strong);border-radius:10px;
  background:color-mix(in srgb,var(--surface) 55%,transparent);}
.ac-empty .ring{width:36px;height:36px;border-radius:50%;flex:none;display:grid;place-items:center;
  border:1px dashed var(--line-strong);color:var(--text-3);}
.ac-empty .ring svg{width:17px;height:17px;stroke:currentColor;fill:none;stroke-width:1.7;
  stroke-linecap:round;stroke-linejoin:round;}
.ac-empty b{display:block;font-size:13px;font-weight:600;color:var(--text-2);}
.ac-empty span{display:block;font-size:11.5px;color:var(--text-3);margin-top:2px;}
"""


def _style(css: str) -> None:
    st.markdown("<style>{}</style>".format(css), unsafe_allow_html=True)


def inject_theme(theme: str = "dark") -> None:
    """注入基础主题（每次 rerun 调用一次，位于页面最前）。

    theme="light" 时在令牌层覆盖为浅色：组件样式全部走 var()，无需第二套规则。
    """
    tokens = _TOKENS + (_LIGHT if theme == "light" else "")
    _style(tokens + _BASE + _RADIO + _QUEUE_META + _HEADER + _CARDS)


def queue_row_css(severities: list[str]) -> None:
    """按队列选项序号为每行上色（st.radio 的选项顺序 = 展示顺序）。

    用 nth-child 生成而非改 label 文本：label 必须保持稳定纯文本，
    否则 Streamlit 会把 widget 识别为新组件（见 app.py 注释中的历史 bug）。
    """
    rules = []
    for index, severity in enumerate(severities, start=1):
        color = RISK_VARS.get(severity, RISK_VARS["UNKNOWN"])
        rules.append(
            '[data-testid="stRadioGroup"][aria-orientation="vertical"]>div:nth-child({i})'
            ' label[data-testid="stRadioOption"]::before{{background:{c};}}'.format(i=index, c=color)
        )
    if rules:
        _style("".join(rules))


def brand_html() -> str:
    """头部左侧：品牌标识 + 产品名 + 一句话定位。"""
    return """
<div class="ac-brand">
  <div class="brand"><svg viewBox="0 0 24 24"><path d="M12 3l7.5 3.2v5.3c0 4.4-3.1 8.3-7.5 9.8-4.4-1.5-7.5-5.4-7.5-9.8V6.2L12 3z"/>
  <path d="M9.2 12.2l2 2 3.6-4"/></svg></div>
  <div class="tt"><b>AlertCopilot</b><span>AI 安全告警智能研判 · 面向 SOC 分析师，AI 辅助研判，人保留最终决策</span></div>
</div>"""


def pills_html(mode: str) -> str:
    """头部右侧状态胶囊：研判模式 + 数据来源。mode: real|mock。"""
    label = "模拟研判" if mode == "mock" else "真实模型研判"
    tone = "warn" if mode == "mock" else "ok"
    return """
<div class="ac-pills">
  <span class="ac-pill {tone}">{label}</span>
  <span class="ac-pill warn">模拟数据</span>
</div>""".format(tone=tone, label=label)


def safe_inline_markdown(text: object) -> str:
    """把模型文本降级为安全的 inline markdown（Y5）。

    `st.markdown` 对普通文本会解析 `![alt](url)` / `[text](url)`，模型输出一旦含外链，
    浏览器就会主动加载外部图片（信息外带）或把分析师引到任意站点。此处：

    - 剥离图片/链接语法，只保留可见文字（`![x](u)` → `x`，`[x](u)` → `x`）
    - 转义 HTML，防止 `unsafe_allow_html=False` 之外的其他注入路径

    保留文字本身（分析师需要看到模型的原始表述），只去掉可点击/可加载的部分。
    """
    plain = _MD_LINK.sub(r"\1", str(text))
    return html.escape(plain)


def verdict_html(disposition_label: str, disposition_tone: str, risk: str,
                 attack_type: str, summary: str, triage_time: str, mode: str,
                 technique_count: int) -> str:
    """研判结论卡：把「定性 / 风险 / 类型 / 结论」从四列文本升级为一张卡。

    三格等分（grid），不再用 flex + 一个 flex:1 的格子——后者会让前两格塌到 45px。

    ⚠️ 安全边界：attack_type / summary 来自**模型输出**（可被 raw_log 内容影响），属于不可信
    输入；本函数返回的 HTML 由调用方以 unsafe_allow_html=True 渲染，故所有插值必须在此转义。
    不要在调用方补 escape —— 渲染层自己负责，否则漏一处就是 XSS 缺口（R2）。
    """
    color = RISK_VARS.get(risk, RISK_VARS["UNKNOWN"])
    # class 名走白名单：tone 若被外部拼接，可注入任意 class
    tone = disposition_tone if disposition_tone in ("warn", "ok", "unk") else "unk"
    mode_label = "模拟研判" if mode == "mock" else "真实模型研判"
    return """
<div class="ac-verdict" style="--sev:{color}">
  <div class="top">
    <div class="cell"><div class="l">行为定性</div><div class="v tone-{tone}">{disp}</div></div>
    <div class="cell"><div class="l">风险等级</div><div class="v mono">{risk}</div></div>
    <div class="cell"><div class="l">攻击类型</div>
      <div class="v" style="font-size:15px;font-weight:600">{attack}</div></div>
  </div>
  <div class="sum">{summary}</div>
  <div class="meta">
    <span class="ac-pill">研判时间 {time}</span>
    <span class="ac-pill info">{mode}</span>
    <span class="ac-pill">ATT&amp;CK {n} 项映射</span>
  </div>
</div>""".format(
        color=color,
        tone=tone,
        disp=html.escape(str(disposition_label)),
        risk=html.escape(str(risk)),
        attack=html.escape(str(attack_type)),
        summary=html.escape(str(summary)),
        time=html.escape(str(triage_time)),
        mode=html.escape(mode_label),
        n=technique_count,
    )
