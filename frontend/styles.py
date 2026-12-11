"""Visual identity for the frontend: beige surfaces, burgundy accents.

Only supported CSS customisation is used. No layout behaviour is replaced.
"""

from __future__ import annotations

import streamlit as st

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
    --beige-100: #F5EFE6;
    --beige-200: #EDE3D5;
    --card: #FFFDF9;
    --burgundy: #800020;
    --burgundy-dark: #5C0018;
    --burgundy-light: #A64D62;
    --text: #292321;
    --text-soft: #756B64;
    --text-muted: #A39A91;
    --border: #DCCDBD;
}

html, body, .stApp, button, input, textarea, [data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"], [data-baseweb="select"] {
    font-family: 'Inter', 'Segoe UI', system-ui, -apple-system, sans-serif;
}

.stApp { background-color: var(--beige-100); color: var(--text); }

/* Chrome of the product: no Streamlit menu, footer or toolbar. */
[data-testid="stHeader"], [data-testid="stToolbar"], #MainMenu, footer,
[data-testid="stDecoration"], [data-testid="stStatusWidget"] {
    display: none !important;
}
.block-container {
    max-width: 1180px;
    padding-top: 2rem;
    padding-bottom: 3.5rem;
}

/* ------------------------------- Sidebar ------------------------------- */
[data-testid="stSidebar"] {
    background-color: var(--beige-200);
    border-right: 1px solid var(--border);
}
[data-testid="stSidebar"] > div:first-child { padding-top: 1.4rem; }
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p { color: var(--text-soft); }

.brand { padding: 0 0 1.1rem 0; }
.brand-name {
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--burgundy);
    letter-spacing: -0.01em;
}
.brand-sub { font-size: 0.76rem; color: var(--text-soft); margin-top: 0.15rem; }

.sidebar-label {
    font-size: 0.68rem !important;
    text-transform: uppercase;
    letter-spacing: 0.14em;
    color: var(--text-muted) !important;
    margin: 0.2rem 0 0.45rem 0 !important;
    font-weight: 600;
}
.sidebar-note { font-size: 0.72rem; color: var(--text-muted); line-height: 1.5; }
.sidebar-divider { height: 1px; background: var(--border); margin: 1.15rem 0 1rem; }

.mode-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.28rem 0.7rem;
    font-size: 0.74rem;
    color: var(--text-soft);
    font-weight: 500;
}
.mode-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--burgundy); }
.mode-dot.api { background: #2E7D4F; }

[data-testid="stSidebar"] [role="radiogroup"] { gap: 0.3rem; }
[data-testid="stSidebar"] [role="radiogroup"] > label {
    padding: 0.5rem 0.7rem;
    border-radius: 10px;
    border: 1px solid transparent;
    transition: none;
}
[data-testid="stSidebar"] [role="radiogroup"] > label:hover { background: var(--card); }
[data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) {
    background: var(--card);
    border-color: var(--border);
}
[data-testid="stSidebar"] [role="radiogroup"] > label:has(input:checked) p {
    color: var(--burgundy);
    font-weight: 600;
}
[data-testid="stSidebar"] [role="radiogroup"] [data-testid="stMarkdownContainer"] p {
    font-size: 0.88rem;
}

/* ------------------------------- Headings ------------------------------ */
.app-header { margin-bottom: 1.5rem; }
.app-header-eyebrow {
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--burgundy-light);
}
.app-header h1 {
    font-size: 1.65rem;
    font-weight: 600;
    letter-spacing: -0.015em;
    color: var(--text);
    margin: 0.25rem 0 0.35rem;
}
.app-header p { color: var(--text-soft); font-size: 0.92rem; margin: 0; max-width: 68ch; }

h2, h3, h4 { color: var(--text); font-weight: 600; letter-spacing: -0.01em; }
[data-testid="stMarkdownContainer"] a {
    color: var(--burgundy);
    text-decoration-color: var(--border);
    text-underline-offset: 2px;
}
[data-testid="stMarkdownContainer"] a:hover { color: var(--burgundy-dark); }
h3 { font-size: 1.02rem; }
[data-testid="stMarkdownContainer"] p { font-size: 0.92rem; }

/* --------------------------------- Cards ------------------------------- */
.kpi-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 1rem 1.1rem 1.05rem;
    height: 100%;
}
.kpi-label {
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: var(--text-muted);
}
.kpi-value {
    font-size: 1.75rem;
    font-weight: 600;
    color: var(--burgundy);
    line-height: 1.25;
    margin-top: 0.3rem;
}
.kpi-hint { font-size: 0.76rem; color: var(--text-soft); margin-top: 0.15rem; }

/* Streamlit draws st.container(border=True) as a vertical block inside a layout
   wrapper. Both selectors keep the rule valid across Streamlit versions. */
div[data-testid="stVerticalBlockBorderWrapper"],
div[data-testid="stLayoutWrapper"] > div[data-testid="stVerticalBlock"] {
    background-color: var(--card) !important;
    border: 1px solid var(--border) !important;
    border-radius: 14px;
}
div[data-testid="stVerticalBlockBorderWrapper"] > div,
div[data-testid="stLayoutWrapper"] > div[data-testid="stVerticalBlock"] > div {
    background-color: transparent !important;
}

.panel-title {
    font-size: 0.95rem;
    font-weight: 600;
    color: var(--text);
    margin-bottom: 0.1rem;
}
.panel-note { font-size: 0.78rem; color: var(--text-muted); margin-bottom: 0.6rem; }

/* -------------------------------- Buttons ------------------------------ */
.stButton > button, .stFormSubmitButton > button,
button[data-testid="stBaseButton-secondary"], button[data-testid="stBaseButton-primary"] {
    background-color: var(--burgundy);
    color: #FFFDF9;
    border: 1px solid var(--burgundy);
    border-radius: 10px;
    font-size: 0.85rem;
    font-weight: 500;
    padding: 0.42rem 0.95rem;
    box-shadow: none;
    transition: none;
}
.stButton > button:hover, .stFormSubmitButton > button:hover,
button[data-testid="stBaseButton-secondary"]:hover, button[data-testid="stBaseButton-primary"]:hover {
    background-color: var(--burgundy-dark);
    border-color: var(--burgundy-dark);
    color: #FFFDF9;
}
.stButton > button:focus, .stFormSubmitButton > button:focus {
    box-shadow: none !important;
    outline: 2px solid var(--burgundy-light);
    outline-offset: 1px;
}
.stButton > button:disabled {
    background-color: var(--beige-200);
    border-color: var(--border);
    color: var(--text-muted);
}
/* Quiet variant: the secondary buttons inside the sidebar and lists. */
[data-testid="stSidebar"] .stButton > button {
    background-color: var(--card);
    color: var(--burgundy);
    border-color: var(--border);
    font-size: 0.8rem;
}
[data-testid="stSidebar"] .stButton > button:hover {
    border-color: var(--burgundy-light);
    background-color: var(--card);
    color: var(--burgundy-dark);
}
.stDownloadButton > button { border-radius: 10px; }

/* Quiet buttons keep the card surface and use burgundy text. */
button[data-testid="stBaseButton-tertiary"] {
    background-color: transparent;
    color: var(--burgundy);
    border: 1px solid var(--border);
}
button[data-testid="stBaseButton-tertiary"]:hover {
    background-color: var(--card);
    border-color: var(--burgundy-light);
    color: var(--burgundy-dark);
}
button[data-testid="stBaseButton-tertiary"] p { font-size: 0.8rem; }

/* --------------------------------- Inputs ------------------------------ */
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stDateInput"] input,
[data-testid="stTextArea"] textarea {
    background-color: var(--card) !important;
    color: var(--text) !important;
    border-radius: 10px !important;
}
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
    background-color: var(--card) !important;
    border-color: var(--border) !important;
    border-radius: 10px !important;
    box-shadow: none !important;
}
[data-baseweb="select"] svg { color: var(--text-soft); }
[data-testid="stWidgetLabel"] p {
    font-size: 0.8rem !important;
    font-weight: 500;
    color: var(--text-soft) !important;
}
[data-testid="stDateInput"] input { color: var(--text) !important; }
[data-testid="stCaptionContainer"] p { color: var(--text-muted); font-size: 0.76rem; }

[role="radiogroup"] > label p { font-size: 0.86rem; }
[data-testid="stSidebar"] [role="radiogroup"] > label p { font-size: 0.88rem; }

hr { border-color: var(--border); }

/* --------------------------------- Tabs -------------------------------- */
[data-baseweb="tab-list"] { gap: 0.35rem; border-bottom: 1px solid var(--border); }
[data-baseweb="tab"] {
    color: var(--text-soft);
    font-size: 0.85rem;
    font-weight: 500;
    padding: 0.4rem 0.2rem;
}
[data-baseweb="tab"][aria-selected="true"] { color: var(--burgundy); }
[data-baseweb="tab-highlight"] { background-color: var(--burgundy); }
[data-baseweb="tab-border"] { background-color: var(--border); }

/* -------------------------------- Tables ------------------------------- */
[data-testid="stDataFrame"], [data-testid="stDataFrameResizable"] {
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    background: var(--card);
}
[data-testid="stDataFrame"] * { font-size: 0.82rem; }

/* -------------------------------- Chat --------------------------------- */
[data-testid="stChatMessage"] {
    background-color: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 0.95rem 1.1rem;
    margin-bottom: 0.55rem;
    gap: 0.75rem;
}
[data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) {
    background-color: var(--beige-200);
}
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] p {
    font-size: 0.9rem;
    line-height: 1.62;
    color: var(--text);
}
[data-testid="stChatMessage"] ul { margin: 0.2rem 0 0.4rem; }
[data-testid="stChatMessage"] li { font-size: 0.9rem; line-height: 1.55; }
[data-testid="stChatMessage"] [data-testid="stCaptionContainer"] p {
    font-size: 0.7rem;
    color: var(--text-muted);
    margin-top: 0.35rem;
}
[data-testid="stChatMessageAvatarCustom"], [data-testid="stChatMessageAvatarUser"],
[data-testid="stChatMessageAvatarAssistant"] {
    background-color: var(--burgundy) !important;
    color: #FFFDF9 !important;
    border-radius: 10px;
}
[data-testid="stChatMessageAvatarCustom"] svg { fill: #FFFDF9; color: #FFFDF9; }

[data-testid="stChatInput"] {
    background-color: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
}
[data-testid="stChatInput"] textarea {
    background-color: var(--card) !important;
    color: var(--text) !important;
    font-size: 0.9rem;
}
[data-testid="stChatInput"] button { color: var(--burgundy); }
[data-testid="stChatInput"] button svg { fill: var(--burgundy); }

/* ------------------------------- Indicators ---------------------------- */
.pill {
    display: inline-block;
    padding: 0.16rem 0.55rem;
    border-radius: 999px;
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.01em;
}
.pill-confirmed { background: #F2E2E6; color: var(--burgundy); }
.pill-pending { background: #F7EBDD; color: #8A5A1B; }
.pill-completed { background: #E9E4DC; color: #5C544D; }
.pill-cancelled { background: #F4DEDA; color: #9B2C22; }

.slot-row { display: flex; flex-wrap: wrap; gap: 0.35rem; align-items: center; }
.slot-chip {
    background: var(--beige-200);
    border: 1px solid var(--border);
    color: var(--burgundy-dark);
    border-radius: 8px;
    padding: 0.22rem 0.55rem;
    font-size: 0.76rem;
    font-weight: 500;
}
.muted-text { color: var(--text-muted); font-size: 0.8rem; }
.field-error { color: #9B2C22; font-size: 0.78rem; margin: -0.35rem 0 0.55rem 0; }
.mono { font-family: 'SFMono-Regular', Consolas, monospace; font-size: 0.82rem; }

/* --------------------------- Detail panels ----------------------------- */
.detail-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 1.15rem 1.25rem;
    margin: 0.4rem 0 1rem;
}
.detail-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    flex-wrap: wrap;
    margin-bottom: 0.85rem;
}
.detail-title { font-size: 1rem; font-weight: 600; color: var(--text); }
.detail-reference { font-size: 0.76rem; color: var(--text-muted); letter-spacing: 0.04em; }
.detail-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 0.75rem 1rem;
}
.detail-label {
    font-size: 0.68rem;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: var(--text-muted);
    font-weight: 600;
}
.detail-value { font-size: 0.88rem; color: var(--text); margin-top: 0.15rem; word-break: break-word; }

.list-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.75rem;
    padding: 0.58rem 0;
    border-bottom: 1px solid #EFE6DA;
}
.list-row:last-child { border-bottom: none; }
.list-main { font-size: 0.84rem; color: var(--text); }
.list-sub { font-size: 0.74rem; color: var(--text-muted); margin-top: 0.1rem; }

/* ------------------------------ Empty state ---------------------------- */
.empty-state {
    background: var(--card);
    border: 1px dashed var(--border);
    border-radius: 14px;
    padding: 2.2rem 1.5rem;
    text-align: center;
    margin: 0.5rem 0 1rem;
}
.empty-state-title { font-size: 1rem; font-weight: 600; color: var(--text); }
.empty-state p { color: var(--text-soft); font-size: 0.88rem; margin: 0.4rem auto 0; max-width: 46ch; }

/* ------------------------------ Responsive ----------------------------- */
@media (max-width: 820px) {
    .block-container { padding-left: 1.1rem; padding-right: 1.1rem; }
    .app-header h1 { font-size: 1.4rem; }
    .kpi-value { font-size: 1.45rem; }
    .detail-grid { grid-template-columns: 1fr 1fr; }
}
</style>
"""


def inject_styles() -> None:
    """Add the shared style sheet to the page."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
