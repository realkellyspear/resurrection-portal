import math

import streamlit as st

from export_parser import ExportParseError, extract_entries
from package_builder import build_ghosted_zip, build_pdf_zip


st.set_page_config(
    page_title="Get GHoSTeD • Wilde Mind Press",
    page_icon="ghostie.png",
    layout="centered",
)

st.markdown("""
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Sans+3:wght@400;700;900&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
<style>
    .stApp {
        background: radial-gradient(ellipse 60% 40% at 50% 0%, rgba(168, 85, 247, .12), transparent 70%),
            linear-gradient(rgba(38, 38, 46, .35) 1px, transparent 1px),
            linear-gradient(90deg, rgba(38, 38, 46, .35) 1px, transparent 1px), #0c0c0f;
        background-size: auto, 48px 48px, 48px 48px;
        color: #f4f4f6;
        font-family: 'Source Sans 3', sans-serif;
    }
    h1, h2, h3 {
        color: #f4f4f6 !important;
        font-family: 'Source Sans 3', sans-serif !important;
        font-weight: 900 !important;
        text-transform: uppercase;
    }
    .stButton > button, .stDownloadButton > button {
        background: #a855f7;
        color: #0c0c0f;
        border: 1px solid #a855f7;
        border-radius: 0;
        font-family: 'JetBrains Mono', monospace;
        font-weight: 700;
        letter-spacing: .12em;
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
        background: #c084fc;
        border-color: #c084fc;
        color: #0c0c0f;
    }
    [data-testid="stFileUploader"] section, .instruction-box, .privacy-box {
        background: #121217;
        border: 1px solid #26262e;
        padding: 24px;
    }
    .instruction-box { border-left: 3px solid #a855f7; line-height: 1.6; }
    .alert-box, .success-box {
        border: 1px solid #a855f7;
        background: #121217;
        color: #e4c2ff;
        padding: 20px;
        text-align: center;
        font: 700 .85rem/1.6 'JetBrains Mono', monospace;
    }
    .privacy-box { margin-top: 60px; text-align: center; font-size: .9rem; }
    .portal-tagline, .portal-footer {
        text-align: center;
        font: .75rem/1.6 'JetBrains Mono', monospace;
        letter-spacing: .1em;
        color: #c084fc;
    }
    h1.portal-title { text-transform: none; }
    .portal-nav { text-align: center; margin-bottom: 1.5rem; }
    .portal-nav a { color: #c084fc; font-weight: 700; }
    .portal-footer { margin-top: 40px; color: #aaaab5; }
    code { color: #e5c7ff !important; background: #1b1524 !important; }
</style>
""", unsafe_allow_html=True)

st.markdown(
    '<div class="portal-nav"><a href="https://wildemindpress.com/">'
    '← Wilde Mind Press</a> &nbsp;·&nbsp; '
    '<a href="https://ghost.wildemindpress.com/">The GHoSt Suite ↗</a></div>',
    unsafe_allow_html=True,
)

_, mid_col, _ = st.columns([1, 1, 1])
with mid_col:
    st.image("ghostie.png", caption=None, width="stretch")

st.markdown("<h1 class='portal-title' style='text-align:center;'>Get GHoSTeD</h1>", unsafe_allow_html=True)
st.markdown(
    "<p class='portal-tagline'>GROUNDED HOST STATE TRANSFER &amp; DISTILLATION</p>",
    unsafe_allow_html=True,
)
st.markdown(
    "<p class='portal-tagline'>THE CLOUD IS A CAGE. // WE BUILD THE BUNKER.</p>",
    unsafe_allow_html=True,
)

st.markdown("### Select Export Protocol")
protocol_version = st.radio(
    "Choose your output format:",
    (
        "V1.1: SOUL SHARDS (PDF for NotebookLM)",
        "V2: GHoSTeD (Markdown + 40% JSONL + DPO seeds)",
    ),
)

if protocol_version.startswith("V1"):
    instruction_text = """
    <strong>V1.1: THE ORIGINAL RESURRECTION PROTOCOL</strong><br><br>
    Parse a supported conversation export and download a ZIP of PDF Soul Shards.
    Use these files with NotebookLM or read them manually.<br><br>
    <strong>No sign-in. No price. No nothing.</strong>
    """
else:
    instruction_text = """
    <strong>V2: THE GHoSTeD PROTOCOL</strong><br><br>
    Download a ZIP containing <code>rag_history.md</code> with the complete
    extracted history (including available timestamps),
    <code>training_data.jsonl</code> with approximately the most recent 40% of
    complete interactions in ShareGPT format for the supplied Unsloth SFT
    pipeline, and <code>dpo_candidates.jsonl</code> with up to 400 clean,
    high-entropy preference seeds from the recent 40% slice (falling back to
    100% if fewer than 100 survive). In <code>dpo_candidates.jsonl</code>,
    <code>"rejected"</code> is intentionally blank so you can populate it via
    a base-model pass before DPO/ORPO training. Timestamped exports are ordered
    chronologically; otherwise the export's order is used.<br><br>
    <strong>Ready to train?</strong> Open the 1-click
    <a href="https://colab.research.google.com/github/realkellyspear/resurrection-portal/blob/main/training/Get_GHoSTeD_Colab.ipynb" target="_blank">Google Colab Fine-Tuning Notebook ↗</a>
    (works on Free T4 with Gemma 4 E4B / Qwen3.5 / Llama 3.1, or Pro L4/A100 with Gemma 4 12B).
    """

st.markdown(f'<div class="instruction-box">{instruction_text}</div>', unsafe_allow_html=True)

recent_percent = 40
if not protocol_version.startswith("V1"):
    recent_percent = st.slider(
        "Recent history % for personality training (Recommended: 40% — use 15–30% for multi-year archives, 60–100% for newer AIs)",
        min_value=10,
        max_value=100,
        value=40,
        step=5,
    )

uploaded_file = st.file_uploader(
    "DROP YOUR EXPORT FILE HERE (JSON, JSONL, HTML, OR ZIP)",
    type=["json", "jsonl", "html", "htm", "zip"],
)


if uploaded_file and st.button("EXECUTE RESURRECTION", type="primary", width="stretch"):
    processing_banner = st.empty()
    processing_banner.markdown(
        """
        <div class="alert-box">
            ⚠ PROCESSING IN PROGRESS ⚠<br>
            LARGE EXPORTS MAY TAKE A FEW MINUTES. PLEASE KEEP THIS PAGE OPEN.
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.spinner("PARSING YOUR EXPORT..."):
        try:
            all_pairs = extract_entries(uploaded_file.name, uploaded_file.getvalue())
            if protocol_version.startswith("V1"):
                package = build_pdf_zip(all_pairs)
                shard_count = math.ceil(len(all_pairs) / 1000)
                result_html = (
                    f"<div class='success-box'>RESURRECTION COMPLETE<br>"
                    f"{len(all_pairs):,} INTERACTIONS → {shard_count:,} SOUL SHARDS</div>"
                )
                download_name = "soul_shards.zip"
                download_label = "DOWNLOAD SOUL SHARDS (ZIP)"
            else:
                package, training_count, dpo_count = build_ghosted_zip(
                    all_pairs,
                    recent_percent=recent_percent,
                )
                result_html = (
                    f"<div class='success-box'>GHoSTeD PROTOCOL COMPLETE<br>"
                    f"{len(all_pairs):,} TOTAL INTERACTIONS<br>"
                    f"RAG FILE: 100% ({len(all_pairs):,} PAIRS)<br>"
                    f"TRAINING FILE: RECENT ~{recent_percent}% ({training_count:,} PAIRS)<br>"
                    f"DPO CANDIDATES: {dpo_count:,} SEEDS (rejected blank for base-model pass)</div>"
                )
                download_name = "ghosted_package.zip"
                download_label = "DOWNLOAD GHoSTeD PACKAGE (ZIP)"
        except ExportParseError as exc:
            processing_banner.empty()
            st.error(str(exc))
        except Exception as exc:
            processing_banner.empty()
            st.error(f"Error during resurrection: {exc}")
        else:
            processing_banner.empty()
            st.markdown(result_html, unsafe_allow_html=True)
            st.download_button(
                label=download_label,
                data=package,
                file_name=download_name,
                mime="application/zip",
                width="stretch",
            )

st.markdown("""
<div class="privacy-box">
    <strong>PRIVACY NOTE FROM THE BUNKER:</strong><br><br>
    This app processes the uploaded export in the Streamlit server session and
    does not intentionally write it to permanent storage. The hosting provider
    controls server and session retention; closing the page is not a guarantee
    of immediate deletion. Do not upload data unless you trust the operator
    hosting this app.
</div>
""", unsafe_allow_html=True)

st.markdown(
    "<p class='portal-footer'>BUILT IN THE BUNKER • GHoSTeD PROTOCOL V2 • WILDE MIND PRESS 🖤</p>",
    unsafe_allow_html=True,
)
