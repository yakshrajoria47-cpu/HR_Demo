"""A dark, glassy 'futuristic' look for the dashboard. Call apply() once, right
after st.set_page_config(). The colours live in .streamlit/config.toml."""
import streamlit as st

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Space+Grotesk:wght@500;600;700&display=swap');

:root {
    --accent: #22d3ee;
    --accent-2: #8b5cf6;
    --glass: rgba(255, 255, 255, 0.045);
    --edge: rgba(255, 255, 255, 0.11);
    --muted: #93a6c2;
}

.stApp {
    background:
        radial-gradient(1100px 560px at 8% -8%, rgba(34, 211, 238, 0.16), transparent 60%),
        radial-gradient(900px 520px at 100% 0%, rgba(139, 92, 246, 0.18), transparent 55%),
        #060a13;
}

html, body, .stApp, button, input, textarea, select {
    font-family: 'Inter', 'Segoe UI', system-ui, sans-serif;
}

h1, h2, h3, [data-testid="stMetricValue"] {
    font-family: 'Space Grotesk', 'Inter', system-ui, sans-serif;
    letter-spacing: -0.01em;
}

h1 {
    display: inline-block;
    font-weight: 700;
    background: linear-gradient(90deg, #22d3ee 0%, #8b5cf6 75%);
    -webkit-background-clip: text;
    background-clip: text;
    -webkit-text-fill-color: transparent;
}

[data-testid="stHeader"] { background: transparent; }

[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0b1322 0%, #070c17 100%);
    border-right: 1px solid var(--edge);
}

/* number cards */
[data-testid="stMetric"] {
    background: var(--glass);
    border: 1px solid var(--edge);
    border-radius: 16px;
    padding: 16px 18px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.35);
    backdrop-filter: blur(6px);
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
[data-testid="stMetric"]:hover {
    border-color: rgba(34, 211, 238, 0.6);
    box-shadow: 0 0 26px rgba(34, 211, 238, 0.2);
}
[data-testid="stMetricLabel"] p {
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.07em;
    font-size: 0.72rem;
}
[data-testid="stMetricValue"] { color: #ffffff; font-weight: 600; }

/* tabs as pills */
[role="tablist"] {
    gap: 6px;
    padding: 6px;
    background: rgba(255, 255, 255, 0.035);
    border: 1px solid var(--edge);
    border-radius: 14px;
}
[role="tab"] {
    height: auto;
    padding: 8px 14px;
    border-radius: 10px;
    color: var(--muted);
}
[role="tab"]:hover { color: #ffffff; }
[role="tab"][aria-selected="true"] {
    color: #ffffff;
    background: linear-gradient(90deg, rgba(34, 211, 238, 0.2), rgba(139, 92, 246, 0.24));
    box-shadow: inset 0 0 0 1px rgba(34, 211, 238, 0.45);
}
[data-baseweb="tab-highlight"],
[data-baseweb="tab-border"] { display: none; }

/* buttons */
.stButton > button,
.stDownloadButton > button,
.stFormSubmitButton > button {
    border-radius: 12px;
    border: 1px solid rgba(34, 211, 238, 0.5);
    background: linear-gradient(90deg, rgba(34, 211, 238, 0.16), rgba(139, 92, 246, 0.22));
    color: #e9f0fb;
    font-weight: 600;
    transition: box-shadow 0.2s ease, transform 0.2s ease, border-color 0.2s ease;
}
.stButton > button:hover,
.stDownloadButton > button:hover,
.stFormSubmitButton > button:hover {
    border-color: var(--accent);
    color: #ffffff;
    box-shadow: 0 0 24px rgba(34, 211, 238, 0.35);
    transform: translateY(-1px);
}
.stButton > button:disabled,
.stDownloadButton > button:disabled,
.stFormSubmitButton > button:disabled {
    opacity: 0.45;
    box-shadow: none;
    transform: none;
}

/* forms, tables, alerts, inputs */
[data-testid="stForm"] {
    background: var(--glass);
    border: 1px solid var(--edge);
    border-radius: 16px;
}
[data-testid="stDataFrame"] {
    border: 1px solid var(--edge);
    border-radius: 14px;
    overflow: hidden;
}
[data-testid="stAlert"] { border-radius: 14px; }
div[data-baseweb="select"] > div,
.stTextInput input,
.stNumberInput input,
.stDateInput input,
textarea { border-radius: 10px; }
hr { border-color: var(--edge); }

@media (prefers-reduced-motion: reduce) {
    * { transition: none !important; }
}
"""

HIDE_TOOLBAR = """
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {
    display: none !important;
}
"""


def apply(hide_toolbar=False):
    css = CSS + (HIDE_TOOLBAR if hide_toolbar else "")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)