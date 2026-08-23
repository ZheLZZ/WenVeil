from __future__ import annotations

import queue
import threading
import time
from html import escape
from pathlib import Path
from typing import Any, Callable, Iterator

import gradio as gr
import pandas as pd
from pydantic import SecretStr, ValidationError

from wenveil.llm.client import ModelConfig, OpenAICompatibleClient
from wenveil.llm.schemas import EntityType
from wenveil.services.anonymization_service import apply_masking_strategy, apply_numbering_strategy
from wenveil.services.document_service import export_redacted_document
from wenveil.services.entity_manager import add_manual_entity, resolve_overlapping_occurrences
from wenveil.services.recognition_service import (
    RecognitionProgress,
    RecognitionResult,
    recognize_segments,
)
from wenveil.utils.config import (
    load_api_key,
    load_defaults,
    local_config_status,
    save_model_config,
)
from wenveil.web.review_view import (
    REVIEW_COLUMNS,
    REVIEW_MODES,
    REVIEW_MODE_SUMMARY,
    apply_dataframe_edits,
    entities_to_dataframe,
)
from wenveil.web.state_manager import AppSession, SessionStore


STORE = SessionStore()

THEME = gr.themes.Soft(
    primary_hue=gr.themes.colors.blue,
    secondary_hue=gr.themes.colors.emerald,
    neutral_hue=gr.themes.colors.slate,
    radius_size=gr.themes.sizes.radius_lg,
    spacing_size=gr.themes.sizes.spacing_md,
    font=("Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", "system-ui", "sans-serif"),
    font_mono=("Cascadia Mono", "Consolas", "monospace"),
)

CSS = r"""
:root {
  --wr-navy: #10233f;
  --wr-blue: #2563eb;
  --wr-blue-dark: #1d4ed8;
  --wr-cyan: #0891b2;
  --wr-green: #059669;
  --wr-ink: #172033;
  --wr-muted: #64748b;
  --wr-line: #dbe4f0;
  --wr-surface: rgba(255, 255, 255, 0.94);
  --wr-shadow: 0 18px 42px rgba(15, 35, 64, 0.09);
}

html { scroll-behavior: smooth; }
body {
  background:
    radial-gradient(circle at 6% 4%, rgba(37, 99, 235, 0.11), transparent 28rem),
    radial-gradient(circle at 94% 10%, rgba(5, 150, 105, 0.08), transparent 25rem),
    #f5f8fc !important;
}
.gradio-container {
  width: 100% !important;
  min-width: 0 !important;
  max-width: 1480px !important;
  margin: 0 auto !important;
  padding: clamp(10px, 2vw, 24px) clamp(10px, 2vw, 24px) 48px !important;
  color: var(--wr-ink) !important;
  box-sizing: border-box !important;
  overflow-x: hidden !important;
}
.gradio-container > .main,
.gradio-container > .main > .wrap,
.gradio-container main.contain,
.gradio-container .column {
  width: 100% !important;
  min-width: 0 !important;
  max-width: 100% !important;
  box-sizing: border-box !important;
}
.gradio-container > .main {
  padding: clamp(8px, 2.5vw, 32px) !important;
}
.edge-to-edge {
  width: 100% !important;
  min-width: 0 !important;
  max-width: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
}
.edge-to-edge .html-container,
.edge-to-edge .prose {
  width: 100% !important;
  max-width: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
}

.app-hero {
  position: relative;
  overflow: hidden;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 22px;
  min-height: 190px;
  padding: 30px 34px;
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 24px;
  color: white;
  background:
    linear-gradient(118deg, rgba(15, 35, 64, 0.98), rgba(30, 64, 175, 0.96) 62%, rgba(8, 145, 178, 0.92));
  box-shadow: 0 22px 52px rgba(15, 35, 64, 0.20);
}
.app-hero::before {
  content: "";
  position: absolute;
  width: 320px;
  height: 320px;
  right: -105px;
  top: -190px;
  border: 52px solid rgba(255, 255, 255, 0.08);
  border-radius: 50%;
}
.app-hero::after {
  content: "";
  position: absolute;
  width: 190px;
  height: 190px;
  left: 39%;
  bottom: -150px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.06);
}
.brand-mark {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 76px;
  height: 76px;
  border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 21px;
  background: rgba(255, 255, 255, 0.13);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.26), 0 12px 28px rgba(0,0,0,.13);
  backdrop-filter: blur(12px);
}
.hero-copy { position: relative; z-index: 1; min-width: 0; }
.hero-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  color: #c7f9e9;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: .08em;
}
.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #34d399;
  box-shadow: 0 0 0 5px rgba(52, 211, 153, 0.15);
}
.hero-copy h1 {
  margin: 0 !important;
  color: white !important;
  font-size: clamp(30px, 3.2vw, 46px) !important;
  line-height: 1.12 !important;
  letter-spacing: -.035em;
}
.hero-copy h1 small {
  display: inline-block;
  margin-left: 10px;
  color: #a7f3d0;
  font-size: .43em;
  font-weight: 700;
  letter-spacing: .055em;
  vertical-align: .22em;
}
.hero-copy p {
  max-width: 720px;
  margin: 10px 0 0 !important;
  color: #dbeafe !important;
  font-size: 15px;
  line-height: 1.72;
}
.hero-metrics {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(3, minmax(92px, 1fr));
  gap: 8px;
}
.hero-metric {
  min-width: 96px;
  padding: 13px 14px;
  border: 1px solid rgba(255,255,255,.18);
  border-radius: 14px;
  background: rgba(255,255,255,.10);
  backdrop-filter: blur(10px);
}
.hero-metric strong { display: block; color: white; font-size: 15px; }
.hero-metric span { display: block; margin-top: 3px; color: #bfdbfe; font-size: 11px; }

.workflow-nav {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
  margin: 15px 0 12px;
  padding: 8px;
  border: 1px solid var(--wr-line);
  border-radius: 17px;
  background: rgba(255,255,255,.86);
  box-shadow: 0 8px 24px rgba(15,35,64,.055);
  backdrop-filter: blur(10px);
}
.workflow-nav a {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 10px 12px;
  border-radius: 12px;
  color: #475569 !important;
  text-decoration: none !important;
  transition: .18s ease;
}
.workflow-nav a:hover { background: #eff6ff; color: var(--wr-blue) !important; transform: translateY(-1px); }
.workflow-nav b {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  color: var(--wr-blue);
  background: #dbeafe;
  font-size: 12px;
}
.workflow-nav span { overflow: hidden; font-size: 13px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }

.service-strip {
  display: grid !important;
  grid-template-columns: minmax(0, 1fr) 132px !important;
  align-items: center !important;
  margin: 0 0 12px;
  padding: 10px 12px !important;
  border: 1px solid #b7e4d3 !important;
  border-radius: 15px !important;
  background: linear-gradient(90deg, #ecfdf5, #f0fdfa) !important;
  box-shadow: none !important;
}
.service-strip > div:first-child { flex: 1 1 auto !important; min-width: 0 !important; }
.service-copy { color: #065f46; font-size: 13px; line-height: 1.5; }
.service-copy strong { color: #064e3b; }
.service-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  margin-right: 10px;
  padding: 5px 9px;
  border-radius: 999px;
  color: #047857;
  background: #d1fae5;
  font-weight: 800;
}
.shutdown-button { flex: 0 0 132px !important; min-width: 132px !important; max-width: 132px !important; }
.shutdown-button button { min-height: 38px !important; border-radius: 11px !important; }
.shutdown-status { margin: -5px 0 10px !important; color: #047857; font-size: 12px; }

#privacy-banner, #risk-notes {
  margin: 0 0 14px !important;
  padding: 13px 16px !important;
  border: 1px solid #fed7aa !important;
  border-left: 5px solid #f59e0b !important;
  border-radius: 13px !important;
  background: linear-gradient(90deg, #fff7ed, #fffbeb) !important;
  color: #7c2d12 !important;
  box-shadow: none !important;
}
#privacy-banner .prose, #risk-notes .prose {
  margin: 0 !important;
  padding: 0 !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
}
#privacy-banner p, #risk-notes p { margin: 0 !important; line-height: 1.65; }

.step-card {
  margin-top: 12px !important;
  overflow: hidden;
  border: 1px solid var(--wr-line) !important;
  border-radius: 18px !important;
  background: var(--wr-surface) !important;
  box-shadow: var(--wr-shadow) !important;
}
.step-card > button, .step-card > .label-wrap {
  min-height: 54px !important;
  color: var(--wr-navy) !important;
  font-weight: 800 !important;
  letter-spacing: .01em;
  background: linear-gradient(90deg, #ffffff, #f8fbff) !important;
}
.section-lead {
  display: flex;
  align-items: center;
  gap: 11px;
  margin: 2px 0 12px;
  padding: 10px 12px;
  border-radius: 12px;
  color: #475569;
  background: #f8fafc;
  font-size: 13px;
  line-height: 1.55;
}
.section-lead .lead-icon {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  color: white;
  background: linear-gradient(135deg, var(--wr-blue), var(--wr-cyan));
  font-weight: 900;
}

.risk-overview {
  padding: 0 !important;
  border: 0 !important;
  background: transparent !important;
}
.risk-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
}
.risk-metric {
  min-width: 0;
  padding: 15px 16px;
  border: 1px solid #dbe7f5;
  border-radius: 14px;
  background: linear-gradient(145deg, #ffffff, #f7faff);
  box-shadow: 0 7px 18px rgba(15,35,64,.045);
}
.risk-metric span {
  display: block;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.risk-metric strong {
  display: block;
  margin-top: 7px;
  color: var(--wr-navy);
  font-size: 23px;
  line-height: 1;
}
.risk-metric.is-safe { border-color: #b7e4d3; background: linear-gradient(145deg, #ffffff, #f0fdf8); }
.risk-metric.is-safe strong { color: #047857; }
.risk-metric.is-warning { border-color: #fed7aa; background: linear-gradient(145deg, #ffffff, #fff7ed); }
.risk-metric.is-warning strong { color: #c2410c; }
.risk-empty {
  display: grid;
  min-height: 116px;
  place-items: center;
  padding: 20px;
  border: 1.5px dashed #b8c8dc;
  border-radius: 14px;
  color: #64748b;
  background: #f8fafc;
  font-size: 13px;
}
.config-save-row {
  align-items: end !important;
  margin-top: 4px;
  padding: 10px 12px !important;
  border: 1px solid #dbe7f5 !important;
  border-radius: 13px !important;
  background: #f8fbff !important;
}
.config-status {
  margin: 8px 0 10px !important;
  padding: 9px 12px !important;
  border-radius: 11px !important;
  color: #475569 !important;
  background: #f8fafc !important;
  font-size: 12px !important;
}

.upload-dropzone {
  border: 1.5px dashed #93b4ea !important;
  border-radius: 15px !important;
  background: linear-gradient(135deg, #f8fbff, #f0f7ff) !important;
}
.upload-dropzone:hover { border-color: var(--wr-blue) !important; background: #eff6ff !important; }
.file-info, .review-status, .export-status {
  padding: 11px 14px !important;
  border: 1px solid var(--wr-line) !important;
  border-radius: 12px !important;
  background: #f8fafc !important;
  box-shadow: none !important;
}
#model-status {
  min-height: 72px;
  padding: 11px 14px !important;
  border: 1px solid #bfdbfe !important;
  border-left: 5px solid var(--wr-blue) !important;
  border-radius: 12px !important;
  background: linear-gradient(90deg, #eff6ff, #f8fbff) !important;
}
#model-status .prose {
  margin: 0 !important;
  padding: 0 !important;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
}

.review-guide {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 9px;
  margin-bottom: 12px;
}
.guide-item {
  padding: 12px 13px;
  border: 1px solid #dbe7f5;
  border-radius: 12px;
  background: #f8fbff;
  color: #475569;
  font-size: 12px;
  line-height: 1.5;
}
.guide-item b { display: block; margin-bottom: 3px; color: var(--wr-navy); font-size: 13px; }
.guide-item i {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  margin-right: 5px;
  border-radius: 7px;
  color: white;
  background: var(--wr-blue);
  font-style: normal;
}
.review-table {
  width: 100% !important;
  min-width: 0 !important;
  max-width: 100% !important;
  border: 1px solid var(--wr-line) !important;
  border-radius: 14px !important;
  overflow: hidden;
}
.review-table table thead { background: #eff6ff !important; }
.review-table table th { color: var(--wr-navy) !important; font-weight: 800 !important; }
.review-table table th:nth-last-child(-n+2),
.review-table table td:nth-last-child(-n+2) { display: none !important; }
.review-actions {
  align-items: end !important;
  padding: 8px !important;
  border: 1px solid #e2e8f0 !important;
  border-radius: 13px !important;
  background: #f8fafc !important;
}

.export-callout {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
  padding: 16px 18px;
  border: 1px solid #bfdbfe;
  border-radius: 14px;
  background: linear-gradient(110deg, #eff6ff, #ecfeff);
}
.export-callout strong { display: block; color: var(--wr-navy); font-size: 15px; }
.export-callout span { color: #52647c; font-size: 12px; }
.safety-badge { flex: 0 0 auto; padding: 7px 10px; border-radius: 999px; color: #047857; background: #d1fae5; font-size: 12px; font-weight: 800; }
.download-box {
  min-height: 130px !important;
  max-height: 160px !important;
  border-radius: 13px !important;
  background: #f8fafc !important;
}

button.primary {
  border: none !important;
  background: linear-gradient(135deg, var(--wr-blue), var(--wr-blue-dark)) !important;
  box-shadow: 0 8px 18px rgba(37,99,235,.18) !important;
}
button.primary:hover { transform: translateY(-1px); box-shadow: 0 10px 22px rgba(37,99,235,.24) !important; }
button.secondary { border-color: #cbd5e1 !important; }
button { transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease !important; }
input, textarea, select { border-radius: 10px !important; }

.app-footer {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  margin-top: 18px;
  padding: 15px 4px 2px;
  border-top: 1px solid var(--wr-line);
  color: #64748b;
  font-size: 12px;
}
.app-footer strong { color: #334155; }

@media (max-width: 1050px) {
  .app-hero { grid-template-columns: auto 1fr; }
  .hero-metrics { grid-column: 1 / -1; }
  .workflow-nav { grid-template-columns: repeat(5, minmax(44px, 1fr)); }
  .workflow-nav a { justify-content: center; padding: 9px 5px; }
  .workflow-nav span { display: none; }
  .risk-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  body .gradio-container { padding: 12px 10px 30px !important; }
  .gradio-container > .main { padding: 0 !important; }
  .app-hero { grid-template-columns: 1fr; padding: 24px 20px; border-radius: 18px; }
  .brand-mark { width: 62px; height: 62px; }
  .hero-metrics { grid-column: auto; grid-template-columns: repeat(3, 1fr); }
  .hero-metric { min-width: 0; padding: 10px; }
  .review-guide { grid-template-columns: 1fr; }
  .risk-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .service-strip { grid-template-columns: 1fr !important; }
  .shutdown-button { max-width: none !important; width: 100% !important; }
  .export-callout, .app-footer { align-items: flex-start; flex-direction: column; }
}
"""

HERO_HTML = """
<header class="app-hero">
  <div class="brand-mark" aria-hidden="true">
    <svg width="48" height="48" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M12 5.5h17l7 7V39a3.5 3.5 0 0 1-3.5 3.5h-20A3.5 3.5 0 0 1 9 39V9a3.5 3.5 0 0 1 3-3.5Z" fill="white" fill-opacity=".96"/>
      <path d="M29 5.5v7h7" fill="#BFDBFE"/>
      <path d="M15.5 20h13M15.5 26h9" stroke="#2563EB" stroke-width="2.7" stroke-linecap="round"/>
      <path d="M4.5 37 40 16.5l4 7L9.5 43.5 4.5 37Z" fill="#14B8A6"/>
      <path d="m13.5 36 5 2.7 10.5-8.9" stroke="white" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  </div>
  <div class="hero-copy">
    <div class="hero-eyebrow"><span class="live-dot"></span>DOCUMENT PRIVACY WORKBENCH</div>
    <h1>文隐匣 <small>WenVeil</small></h1>
    <p>在本机解析、复核并改写 DOCX。模型只负责发现敏感信息，最终替换始终由你确认。</p>
  </div>
  <div class="hero-metrics" aria-label="工具特性">
    <div class="hero-metric"><strong>仅限本机</strong><span>127.0.0.1</span></div>
    <div class="hero-metric"><strong>格式保真</strong><span>字符级映射</span></div>
    <div class="hero-metric"><strong>原件只读</strong><span>永不覆盖</span></div>
  </div>
</header>
"""

WORKFLOW_HTML = """
<nav class="workflow-nav" aria-label="处理流程">
  <a href="#step-upload"><b>01</b><span>选择文档</span></a>
  <a href="#step-scan"><b>02</b><span>扫描风险</span></a>
  <a href="#step-model"><b>03</b><span>模型识别</span></a>
  <a href="#step-review"><b>04</b><span>人工复核</span></a>
  <a href="#step-export"><b>05</b><span>安全导出</span></a>
</nav>
"""


def _empty_review() -> pd.DataFrame:
    return pd.DataFrame(columns=REVIEW_COLUMNS)


def _review_dataframe(
    session: AppSession,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> pd.DataFrame:
    return entities_to_dataframe(session.entities, view_mode=view_mode)


def _model_config(
    api_base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    max_batch_characters: int,
    max_output_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    thinking_mode: str,
) -> ModelConfig:
    return ModelConfig(
        api_base_url=api_base_url or "",
        api_key=SecretStr(api_key or ""),
        model_name=model_name,
        temperature=temperature,
        max_batch_characters=max_batch_characters,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        thinking_mode=thinking_mode,
    )


def _empty_risk_overview() -> str:
    return '<div class="risk-empty">解析 DOCX 后，这里会显示文档结构与风险统计。</div>'


def _risk_overview_html(session: AppSession) -> str:
    risk = session.document.risk
    metrics: list[tuple[str, str, str]] = [
        ("XML 部件", f"{risk.xml_part_count:,}", ""),
        ("文字部件", f"{risk.text_part_count:,}", ""),
        ("逻辑段落", f"{risk.segment_count:,}", ""),
        ("可识别字符", f"{risk.character_count:,}", ""),
        ("文件名", "已纳入识别", "safe"),
        ("表格", f"{risk.table_count:,}", ""),
        ("页眉页脚", f"{risk.header_footer_count:,}", ""),
        ("脚注尾注部件", f"{risk.footnote_endnote_count:,}", ""),
        ("批注", f"{risk.comment_count:,}", ""),
        ("图片", f"{risk.image_count:,}", ""),
        ("嵌入对象", f"{risk.embedded_object_count:,}", ""),
        ("OLE 对象", f"{risk.ole_object_count:,}", ""),
        ("图表 / SmartArt", f"{risk.chart_count} / {risk.smartart_count}", ""),
        ("文本框", f"{risk.textbox_count:,}", ""),
        ("超链接", f"{risk.hyperlink_count:,}", ""),
        ("内容控件", f"{risk.content_control_count:,}", ""),
        ("修订记录", "发现" if risk.has_revisions else "未发现", "warning" if risk.has_revisions else "safe"),
        (
            "宏或异常部件",
            "发现" if risk.has_macros_or_abnormal_parts else "未发现",
            "warning" if risk.has_macros_or_abnormal_parts else "safe",
        ),
    ]
    cards = []
    for label, value, tone in metrics:
        tone_class = f" is-{tone}" if tone else ""
        cards.append(
            f'<div class="risk-metric{tone_class}">'
            f"<span>{escape(label)}</span><strong>{escape(value)}</strong></div>"
        )
    return '<div class="risk-grid">' + "".join(cards) + "</div>"


def parse_upload(upload_path: str | None, old_session_id: str) -> tuple[Any, ...]:
    if old_session_id:
        STORE.remove(old_session_id)
    if not upload_path:
        return "", "未选择文件。", _empty_risk_overview(), "", "", "请选择 DOCX 文件。"
    try:
        session = STORE.create(upload_path)
    except Exception as exc:
        return "", "解析失败。", _empty_risk_overview(), "", "", f"❌ {exc}"
    source = session.document.package.source_path
    info = f"**文件名：** {session.source_filename}　　**大小：** {source.stat().st_size / 1024:.1f} KB"
    warnings = session.document.risk.warnings
    risk_markdown = "\n".join(f"- {item}" for item in warnings) or "未发现需要特别提示的结构风险。"
    output_name = f"{Path(session.source_filename).stem}_脱敏.docx"
    return (
        session.session_id,
        info,
        _risk_overview_html(session),
        risk_markdown,
        output_name,
        "✅ 文档解析完成，尚未向模型发送任何文字。",
    )


def clear_session(session_id: str) -> tuple[Any, ...]:
    if session_id:
        STORE.remove(session_id)
    return "", None, "", _empty_risk_overview(), "", "", _empty_review(), None


def test_model_connection(
    api_base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    max_batch_characters: int,
    max_output_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    thinking_mode: str,
) -> str:
    try:
        config = _model_config(
            api_base_url,
            api_key,
            model_name,
            temperature,
            max_batch_characters,
            max_output_tokens,
            timeout_seconds,
            max_retries,
            thinking_mode,
        )
        return "✅ " + OpenAICompatibleClient(config).test_connection()
    except Exception as exc:
        return f"❌ 连接失败：{exc}"


def save_model_configuration(
    api_base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    max_batch_characters: int,
    max_output_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    thinking_mode: str,
    include_api_key: bool,
) -> str:
    try:
        path = save_model_config(
            api_base_url=api_base_url,
            api_key=api_key,
            model_name=model_name,
            temperature=temperature,
            max_batch_characters=max_batch_characters,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            thinking_mode=thinking_mode,
            include_api_key=include_api_key,
        )
    except ValidationError:
        return "❌ 保存失败：配置值超出允许范围，请检查字符数、超时和重试次数。"
    except (OSError, TypeError, ValueError):
        return "❌ 保存失败：无法写入本地配置文件，请检查目录权限和配置值。"
    key_note = "API Key 已按你的选择保存为本机明文。" if include_api_key else "API Key 未写入文件。"
    return f"✅ 模型配置已保存。{key_note} 位置：`{path}`"


def _progress_text(
    progress: RecognitionProgress,
    *,
    live_elapsed_seconds: float | None = None,
) -> str:
    elapsed = (
        progress.request_elapsed_seconds
        if live_elapsed_seconds is None
        else live_elapsed_seconds
    )
    request_detail = ""
    if progress.current_batch > 0:
        request_detail = (
            f"  \n**本次请求：** {elapsed:.1f} 秒　"
            f"第 {max(1, progress.attempt)} 次尝试　"
            f"流式块：{progress.stream_chunks}　"
            f"已接收：{progress.response_characters} 字符"
        )
        if progress.reasoning_characters:
            request_detail += f"　思考内容：{progress.reasoning_characters} 字符"
    return (
        f"**状态：** {progress.status}  \n"
        f"**批次：** {progress.current_batch}/{progress.total_batches}　"
        f"**字符：** {progress.completed_characters}/{progress.total_characters}　"
        f"**实体：** {progress.recognized_entities}　"
        f"**重试：** {progress.retry_count}"
        f"{request_detail}"
    )


def recognize_in_background(
    session_id: str,
    api_base_url: str,
    api_key: str,
    model_name: str,
    temperature: float,
    max_batch_characters: int,
    max_output_tokens: int,
    timeout_seconds: float,
    max_retries: int,
    thinking_mode: str,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> Iterator[tuple[str, Any]]:
    try:
        session = STORE.get(session_id)
        config = _model_config(
            api_base_url,
            api_key,
            model_name,
            temperature,
            max_batch_characters,
            max_output_tokens,
            timeout_seconds,
            max_retries,
            thinking_mode,
        )
        session, token, job_id = STORE.begin_recognition(session_id)
    except (ValueError, ValidationError) as exc:
        yield f"❌ 配置错误：{exc}", _empty_review()
        return

    events: queue.Queue[tuple[str, Any]] = queue.Queue()

    def progress_callback(progress: RecognitionProgress) -> None:
        events.put(("progress", progress))

    def worker() -> None:
        try:
            result = recognize_segments(
                session.document.scan.segments,
                config,
                token=token,
                progress_callback=progress_callback,
            )
            events.put(("done", result))
        except Exception as exc:
            events.put(("error", exc))

    threading.Thread(target=worker, daemon=True, name="wenveil-recognition").start()
    latest_progress: RecognitionProgress | None = None
    latest_progress_at = time.monotonic()
    while True:
        try:
            event, payload = events.get(timeout=0.75)
        except queue.Empty:
            if not STORE.is_current_recognition(session_id, job_id):
                return
            if latest_progress is not None:
                live_elapsed = latest_progress.request_elapsed_seconds + (
                    time.monotonic() - latest_progress_at
                )
                yield _progress_text(
                    latest_progress,
                    live_elapsed_seconds=live_elapsed,
                ), gr.skip()
            continue
        if event == "progress":
            if not STORE.is_current_recognition(session_id, job_id):
                return
            latest_progress = payload
            latest_progress_at = time.monotonic()
            yield _progress_text(payload), _review_dataframe(session, view_mode)
            continue
        if event == "error":
            if not STORE.finish_recognition(session_id, job_id):
                return
            yield f"❌ 识别失败：{payload}", _review_dataframe(session, view_mode)
            return
        result: RecognitionResult = payload
        if not STORE.commit_recognition(
            session_id,
            job_id,
            result.validation.entities,
        ):
            return
        rejected = len(result.validation.rejected)
        state = "已取消，保留已完成结果" if result.cancelled else "识别完成"
        detail = f"；本地拒绝 {rejected} 条不可信结果" if rejected else ""
        yield (
            f"✅ {state}：共形成 {len(session.entities)} 个去重后的敏感词{detail}。"
            "导出时会按最终复核结果自动脱敏文件名。",
            _review_dataframe(session, view_mode),
        )
        return


def cancel_recognition(session_id: str) -> str:
    try:
        cancelled = STORE.cancel_recognition(session_id)
    except ValueError as exc:
        return f"❌ {exc}"
    if not cancelled:
        return "当前没有正在运行的识别任务。"
    return "正在取消；流式响应会立即中止，尚未返回首个响应时最迟在请求超时后停止。"


def request_program_shutdown(shutdown_callback: Callable[[], None] | None) -> str:
    """Return the browser response before asking the host process to shut down."""
    if shutdown_callback is None:
        return "当前启动方式不支持网页关闭程序，请在启动窗口按 Ctrl+C。"

    def delayed_shutdown() -> None:
        time.sleep(0.8)
        shutdown_callback()

    threading.Thread(
        target=delayed_shutdown,
        daemon=True,
        name="wenveil-shutdown-request",
    ).start()
    return "正在关闭本地服务并清理临时文件；本页面随后将无法访问。"


def save_review(
    session_id: str,
    data: Any,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        warnings = apply_dataframe_edits(data, session.entities)
        message = "✅ 表格修改已保存到当前会话。"
        if warnings:
            message += " " + "；".join(warnings)
        return message, _review_dataframe(session, view_mode)
    except Exception as exc:
        return f"❌ 保存失败：{exc}", data


def auto_resolve_conflicts(
    session_id: str,
    data: Any,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        apply_dataframe_edits(data, session.entities)
        resolved = resolve_overlapping_occurrences(session.entities)
        if resolved:
            message = (
                f"✅ 已自动停用 {resolved} 个重叠位置；保留了范围更完整、"
                "置信度更高的实体。所有原识别项仍保留在表格中。"
            )
        else:
            message = "✅ 当前已启用的替换项之间没有重叠，无需处理。"
        return message, _review_dataframe(session, view_mode)
    except Exception as exc:
        return f"❌ 自动处理失败：{exc}", data


def filter_review(
    session_id: str,
    entity_type: str,
    confidence: float,
    search: str,
    view_mode: str = REVIEW_MODE_SUMMARY,
    data: Any = None,
) -> pd.DataFrame:
    try:
        session = STORE.get(session_id)
        if data is not None:
            apply_dataframe_edits(data, session.entities)
        return entities_to_dataframe(
            session.entities,
            entity_type=entity_type,
            min_confidence=confidence,
            search=search or "",
            view_mode=view_mode,
        )
    except ValueError:
        return _empty_review()


def set_selection(
    session_id: str,
    enabled: bool,
    entity_type: str = "全部",
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        for entity in session.entities:
            if entity_type == "全部" or entity.entity_type.value == entity_type:
                entity.enabled = enabled
                for occurrence in entity.occurrences:
                    occurrence.enabled = enabled
        return "✅ 已更新选择。", _review_dataframe(session, view_mode)
    except ValueError as exc:
        return f"❌ {exc}", _empty_review()


def use_strategy(
    session_id: str,
    strategy: str,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        if strategy == "星号遮盖":
            apply_masking_strategy(session.entities)
        elif strategy == "编号匿名化":
            apply_numbering_strategy(session.entities)
        else:
            return "自定义替换请直接编辑表格中的“最终替换值”。", _review_dataframe(session, view_mode)
        return f"✅ 已应用{strategy}策略。", _review_dataframe(session, view_mode)
    except ValueError as exc:
        return f"❌ {exc}", _empty_review()


def delete_entity(
    session_id: str,
    exact_text: str,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        before = len(session.entities)
        session.entities = [
            entity for entity in session.entities if entity.original_text != exact_text
        ]
        removed = before - len(session.entities)
        return f"✅ 已删除 {removed} 个敏感词。", _review_dataframe(session, view_mode)
    except ValueError as exc:
        return f"❌ {exc}", _empty_review()


def manual_add(
    session_id: str,
    exact_text: str,
    entity_type: str,
    replacement: str,
    segment_id: str,
    view_mode: str = REVIEW_MODE_SUMMARY,
) -> tuple[str, pd.DataFrame]:
    try:
        session = STORE.get(session_id)
        result = add_manual_entity(
            session.entities,
            session.document.scan.segments,
            exact_text=exact_text,
            entity_type=EntityType(entity_type),
            replacement=replacement or None,
            segment_id=segment_id.strip() or None,
        )
        if result.rejected:
            return "❌ " + "；".join(result.rejected), _review_dataframe(session, view_mode)
        session.entities = result.entities
        return "✅ 已新增并定位全部匹配位置。", _review_dataframe(session, view_mode)
    except Exception as exc:
        return f"❌ 新增失败：{exc}", _empty_review()


def show_full_context(session_id: str, segment_id: str) -> str:
    try:
        session = STORE.get(session_id)
        segment = session.document.scan.segments.get((segment_id or "").strip())
        if segment is None:
            return "找不到该 segment。请从复核表复制完整 segment 值。"
        return segment.text
    except ValueError as exc:
        return str(exc)


def export_files(
    session_id: str,
    table_data: Any,
    output_name: str,
    include_entities: bool,
    include_risk: bool,
) -> tuple[list[str] | None, str]:
    try:
        session = STORE.get(session_id)
        apply_dataframe_edits(table_data, session.entities)
        safe_name = Path(output_name or "").name
        if not safe_name.lower().endswith(".docx"):
            safe_name += ".docx"
        if safe_name in {".docx", ""}:
            raise ValueError("输出文件名不能为空。")
        output_path = session.workspace / "outputs" / safe_name
        artifacts = export_redacted_document(
            session.document,
            session.entities,
            output_path,
            export_entities=include_entities,
            export_risk_report=include_risk,
        )
        conflict_detail = (
            f"导出时已自动停用 {artifacts.auto_resolved_conflicts} 个重叠位置。"
            if artifacts.auto_resolved_conflicts
            else ""
        )
        return artifacts.files(), (
            f"✅ 导出完成：`{artifacts.docx_path.name}`。{conflict_detail}原文件未被修改，"
            "结果已通过 ZIP 与 XML 结构校验。"
        )
    except Exception as exc:
        return None, f"❌ 导出失败：{exc}"


def build_app(
    shutdown_callback: Callable[[], None] | None = None,
) -> gr.Blocks:
    defaults = load_defaults()
    type_choices = ["全部"] + [item.value for item in EntityType]
    with gr.Blocks(
        title="文隐匣 · WenVeil",
        fill_width=True,
    ) as demo:
        session_id = gr.State("")
        gr.HTML(HERO_HTML, container=False, elem_classes="edge-to-edge")
        gr.HTML(WORKFLOW_HTML, container=False, elem_classes="edge-to-edge")
        with gr.Row(elem_classes="service-strip"):
            gr.HTML(
                '<div class="service-copy"><span class="service-pill">● 服务运行中</span>'
                '<strong>关闭网页不会退出程序。</strong> 完成工作后请通过右侧按钮或 Windows 托盘菜单安全退出。</div>',
                container=False,
                scale=8,
            )
            shutdown_button = gr.Button(
                "关闭程序",
                variant="stop",
                scale=1,
                elem_classes="shutdown-button",
            )
        shutdown_status = gr.Markdown(elem_classes="shutdown-status", container=False)
        gr.Markdown(
            "⚠️ **隐私提示：** 点击“开始识别”后，DOCX 文件名（不含本机目录）及文档可见文字片段会发送给你配置的第三方模型服务商；图片、嵌入对象及删除修订文字不会发送，也不会被本工具声明为已脱敏。",
            elem_id="privacy-banner",
            container=False,
        )

        with gr.Accordion(
            "01 · 选择并解析 DOCX",
            open=True,
            elem_id="step-upload",
            elem_classes="step-card",
        ):
            gr.HTML(
                '<div class="section-lead"><span class="lead-icon">隐</span>'
                '<span><strong>从原始文件开始</strong><br>仅接受 .docx；点击解析只会读取本地文件，不会调用在线模型。</span></div>',
                container=False,
            )
            upload = gr.File(
                label="拖入或选择 DOCX",
                file_types=[".docx"],
                type="filepath",
                elem_classes="upload-dropzone",
            )
            with gr.Row():
                parse_button = gr.Button("开始解析", variant="primary")
                clear_button = gr.Button("清空")
            file_info = gr.Markdown("未选择文件。", elem_classes="file-info")
            parse_status = gr.Markdown(elem_classes="review-status")

        with gr.Accordion(
            "02 · 文档结构与风险扫描",
            open=True,
            elem_id="step-scan",
            elem_classes="step-card",
        ):
            gr.HTML(
                '<div class="section-lead"><span class="lead-icon">✓</span>'
                '<span><strong>先看清文档边界</strong><br>统计可扫描文字和复杂对象，无法处理的图片、嵌入内容及修订会明确提示。</span></div>',
                container=False,
            )
            scan_table = gr.HTML(
                value=_empty_risk_overview(),
                container=False,
                elem_classes="risk-overview",
            )
            risk_text = gr.Markdown(elem_id="risk-notes")

        with gr.Accordion(
            "03 · 在线模型配置与识别",
            open=True,
            elem_id="step-model",
            elem_classes="step-card",
        ):
            gr.HTML(
                '<div class="section-lead"><span class="lead-icon">AI</span>'
                '<span><strong>模型负责发现，你负责决定</strong><br>发送文件名（不含路径）和逻辑文字片段；API Key 默认仅保留在当前进程内，只有主动勾选后才写入本机配置。</span></div>',
                container=False,
            )
            with gr.Row():
                api_base = gr.Textbox(label="API Base URL", value=defaults.api_base_url)
                api_key = gr.Textbox(label="API Key", value=load_api_key(), type="password")
                model_name = gr.Textbox(label="模型名称", value=defaults.model_name)
            with gr.Row():
                temperature = gr.Slider(0, 2, value=defaults.temperature, step=0.05, label="Temperature")
                batch_chars = gr.Number(value=defaults.max_batch_characters, precision=0, label="单批最大字符数")
                output_tokens = gr.Number(value=defaults.max_output_tokens, precision=0, label="最大输出 Token")
                timeout = gr.Number(value=defaults.timeout_seconds, label="请求超时（秒）")
                retries = gr.Number(value=defaults.max_retries, precision=0, label="最大重试次数")
            thinking_mode = gr.Dropdown(
                choices=[
                    ("自动（硅基流动默认关闭思考）", "auto"),
                    ("关闭思考", "off"),
                    ("开启思考", "on"),
                    ("不发送思考参数", "unset"),
                ],
                value=defaults.thinking_mode,
                label="思考模式",
                info="DeepSeek-V4-Flash 用于实体提取时建议关闭思考，可显著缩短首包等待。",
            )
            with gr.Row(elem_classes="config-save-row"):
                save_api_key = gr.Checkbox(
                    label="同时保存 API Key",
                    value=False,
                    info="可免去下次输入，但会以明文保存在当前 Windows 用户的本地配置文件中。",
                    scale=2,
                )
                gr.Markdown(
                    "其余模型参数会正常保存；不勾选时，配置文件中不会包含 API Key。",
                    container=False,
                    scale=4,
                )
            with gr.Row():
                connection_button = gr.Button("测试连接")
                save_config_button = gr.Button("保存模型配置")
                recognize_button = gr.Button("开始识别", variant="primary")
                cancel_button = gr.Button("取消识别", variant="stop")
            config_status = gr.Markdown(
                local_config_status(),
                elem_classes="config-status",
                container=False,
            )
            model_status = gr.Markdown(
                "**状态：** 尚未连接模型。",
                elem_id="model-status",
                container=False,
            )

        with gr.Accordion(
            "04 · 人工复核与替换策略",
            open=True,
            elem_id="step-review",
            elem_classes="step-card",
        ):
            gr.HTML(
                '<div class="review-guide">'
                '<div class="guide-item"><b><i>1</i>默认一词一行</b>相同“原始文字”汇总显示并共用替换值。</div>'
                '<div class="guide-item"><b><i>2</i>位置仍可单独复核</b>切换到“按出现位置”后可保留某一次出现。</div>'
                '<div class="guide-item"><b><i>3</i>冲突自动处理</b>优先保留更完整、置信度更高的实体。</div>'
                '</div>',
                container=False,
            )
            with gr.Row():
                review_mode = gr.Radio(
                    REVIEW_MODES,
                    value=REVIEW_MODE_SUMMARY,
                    label="复核视图",
                    scale=2,
                )
                filter_type = gr.Dropdown(type_choices, value="全部", label="实体类型")
                filter_confidence = gr.Slider(0, 1, value=0, step=0.05, label="最低置信度")
            with gr.Row():
                filter_search = gr.Textbox(label="搜索原文", scale=4)
                filter_button = gr.Button("筛选", scale=1)
            review_table = gr.Dataframe(
                value=_empty_review(),
                headers=REVIEW_COLUMNS,
                datatype=["bool", "str", "str", "str", "str", "number", "number", "str", "str", "str", "str", "str", "str", "str"],
                interactive=True,
                show_row_numbers=True,
                show_search="search",
                wrap=False,
                max_height=520,
                static_columns=[1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13],
                elem_classes="review-table",
            )
            with gr.Row(elem_classes="review-actions"):
                save_review_button = gr.Button("保存表格修改", variant="primary")
                resolve_conflicts_button = gr.Button("自动处理重叠项")
                select_all_button = gr.Button("全选")
                select_none_button = gr.Button("取消全选")
            with gr.Row(elem_classes="review-actions"):
                select_type = gr.Dropdown(type_choices, value="全部", label="批量实体类型")
                enable_type_button = gr.Button("批量启用")
                disable_type_button = gr.Button("批量禁用")
            with gr.Row(elem_classes="review-actions"):
                strategy = gr.Radio(
                    ["编号匿名化", "星号遮盖", "自定义替换"],
                    value="编号匿名化",
                    label="替换策略",
                    scale=4,
                )
                strategy_button = gr.Button("应用策略", scale=1)
            with gr.Row(elem_classes="review-actions"):
                delete_text = gr.Textbox(
                    label="删除误识别项（填写原始文字）",
                    scale=4,
                )
                delete_button = gr.Button("删除实体", scale=1)
            with gr.Accordion("手动新增敏感词", open=False):
                with gr.Row():
                    manual_text = gr.Textbox(label="原始文字")
                    manual_type = gr.Dropdown(
                        [item.value for item in EntityType],
                        value=EntityType.OTHER_SENSITIVE.value,
                        label="实体类型",
                    )
                    manual_replacement = gr.Textbox(label="最终替换值（可空）")
                    manual_segment = gr.Textbox(label="限定 segment（留空则扫描整份文档）")
                    manual_button = gr.Button("新增并定位")
            with gr.Accordion("查看完整上下文", open=False):
                with gr.Row():
                    context_segment = gr.Textbox(label="segment ID")
                    context_button = gr.Button("查看")
                context_full = gr.Textbox(label="完整逻辑段落", lines=6, interactive=False)
            review_status = gr.Markdown(elem_classes="review-status")

        with gr.Accordion(
            "05 · 生成并安全导出",
            open=True,
            elem_id="step-export",
            elem_classes="step-card",
        ):
            gr.HTML(
                '<div class="export-callout"><div><strong>导出前会再次执行完整性校验</strong>'
                '<span>自动解决重叠项、按最终复核结果脱敏文件名、验证 ZIP 包结构和 XML，并再次确认原文件哈希未变化。</span>'
                '</div><span class="safety-badge">原文件永不覆盖</span></div>',
                container=False,
            )
            with gr.Row():
                output_name = gr.Textbox(label="输出文件名")
                include_entities = gr.Checkbox(label="导出实体清单 JSON", value=False)
                include_risk = gr.Checkbox(label="导出风险报告 JSON", value=True)
            export_button = gr.Button("生成脱敏文档", variant="primary")
            download = gr.File(
                label="下载结果",
                file_count="multiple",
                interactive=False,
                height=145,
                elem_classes="download-box",
            )
            export_status = gr.Markdown(elem_classes="export-status")

        gr.HTML(
            '<footer class="app-footer"><span><strong>文隐匣 · WenVeil</strong> · 本地 OOXML 脱敏工作台</span>'
            '<span>DOCX only · Localhost only · No public share link</span></footer>',
            container=False,
            elem_classes="edge-to-edge",
        )

        parse_button.click(
            parse_upload,
            inputs=[upload, session_id],
            outputs=[session_id, file_info, scan_table, risk_text, output_name, parse_status],
        )
        clear_button.click(
            clear_session,
            inputs=[session_id],
            outputs=[session_id, upload, file_info, scan_table, risk_text, output_name, review_table, download],
            queue=False,
        )
        model_inputs = [
            api_base,
            api_key,
            model_name,
            temperature,
            batch_chars,
            output_tokens,
            timeout,
            retries,
            thinking_mode,
        ]
        connection_button.click(test_model_connection, inputs=model_inputs, outputs=model_status)
        save_config_button.click(
            save_model_configuration,
            inputs=[*model_inputs, save_api_key],
            outputs=config_status,
            queue=False,
        )
        recognize_button.click(
            recognize_in_background,
            inputs=[session_id, *model_inputs, review_mode],
            outputs=[model_status, review_table],
        )
        cancel_button.click(cancel_recognition, inputs=session_id, outputs=model_status, queue=False)
        save_review_button.click(
            save_review,
            inputs=[session_id, review_table, review_mode],
            outputs=[review_status, review_table],
        )
        resolve_conflicts_button.click(
            auto_resolve_conflicts,
            inputs=[session_id, review_table, review_mode],
            outputs=[review_status, review_table],
        )
        filter_button.click(
            filter_review,
            inputs=[
                session_id,
                filter_type,
                filter_confidence,
                filter_search,
                review_mode,
                review_table,
            ],
            outputs=review_table,
        )
        review_mode.change(
            filter_review,
            inputs=[
                session_id,
                filter_type,
                filter_confidence,
                filter_search,
                review_mode,
                review_table,
            ],
            outputs=review_table,
        )
        select_all_button.click(
            lambda sid, mode: set_selection(sid, True, "全部", mode),
            inputs=[session_id, review_mode],
            outputs=[review_status, review_table],
        )
        select_none_button.click(
            lambda sid, mode: set_selection(sid, False, "全部", mode),
            inputs=[session_id, review_mode],
            outputs=[review_status, review_table],
        )
        enable_type_button.click(
            lambda sid, kind, mode: set_selection(sid, True, kind, mode),
            inputs=[session_id, select_type, review_mode],
            outputs=[review_status, review_table],
        )
        disable_type_button.click(
            lambda sid, kind, mode: set_selection(sid, False, kind, mode),
            inputs=[session_id, select_type, review_mode],
            outputs=[review_status, review_table],
        )
        strategy_button.click(
            use_strategy,
            inputs=[session_id, strategy, review_mode],
            outputs=[review_status, review_table],
        )
        delete_button.click(
            delete_entity,
            inputs=[session_id, delete_text, review_mode],
            outputs=[review_status, review_table],
        )
        manual_button.click(
            manual_add,
            inputs=[
                session_id,
                manual_text,
                manual_type,
                manual_replacement,
                manual_segment,
                review_mode,
            ],
            outputs=[review_status, review_table],
        )
        context_button.click(
            show_full_context,
            inputs=[session_id, context_segment],
            outputs=context_full,
        )
        export_button.click(
            export_files,
            inputs=[session_id, review_table, output_name, include_entities, include_risk],
            outputs=[download, export_status],
        )
        shutdown_button.click(
            lambda: request_program_shutdown(shutdown_callback),
            outputs=shutdown_status,
            queue=False,
        )
    return demo
