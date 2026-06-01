import streamlit as st
import os
import re
import tempfile
from google import genai

# Page Config
st.set_page_config(page_title=".NET Log Analyzer", page_icon="🔍", layout="wide")

# Styling
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Syne:wght@400;700;800&display=swap');
html, body, [class*="css"] { font-family: 'Syne', sans-serif; }
code, pre, .stCode { font-family: 'JetBrains Mono', monospace !important; }
.stApp { background: #0d0f14; color: #e2e8f0; }
h1 { font-size: 2.4rem; font-weight: 800; letter-spacing: -1px; }
h2, h3 { font-weight: 700; }
.block-container { padding-top: 2rem; max-width: 1100px; }
div[data-testid="stTextInput"] input {
    background: #161b27 !important; border: 1px solid #2d3748 !important;
    border-radius: 6px !important; color: #e2e8f0 !important;
    font-family: 'JetBrains Mono', monospace !important; font-size: 0.85rem !important;
}
.stButton > button {
    background: #f97316 !important; color: #0d0f14 !important;
    font-family: 'Syne', sans-serif !important; font-weight: 700 !important;
    border: none !important; border-radius: 6px !important;
    padding: 0.5rem 1.5rem !important; transition: opacity 0.2s !important;
}
.stButton > button:hover { opacity: 0.85 !important; }
.error-card {
    background: #1a0a0a; border-left: 4px solid #ef4444; border-radius: 6px;
    padding: 1rem 1.2rem; margin-bottom: 1rem;
    font-family: 'JetBrains Mono', monospace; font-size: 0.82rem;
    color: #fca5a5; white-space: pre-wrap;
}
.source-block {
    background: #111827; border: 1px solid #1f2937; border-radius: 8px;
    padding: 1rem; font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem; overflow-x: auto; color: #d1fae5;
}
.highlight-line {
    background: #7c2d12; color: #fed7aa;
    display: block; width: 100%; border-radius: 2px;
}
.fix-box {
    background: #0f1f0f; border: 1px solid #166534; border-radius: 8px;
    padding: 1.2rem 1.4rem; color: #bbf7d0; line-height: 1.7;
}
.badge {
    display: inline-block; background: #f97316; color: #0d0f14;
    font-size: 0.7rem; font-weight: 700; padding: 2px 8px;
    border-radius: 20px; letter-spacing: 0.5px; margin-bottom: 0.3rem;
}
.upload-note {
    background: #1a1f2e; border: 1px dashed #3b4a6b; border-radius: 8px;
    padding: 0.8rem 1rem; color: #94a3b8; font-size: 0.85rem; margin-bottom: 0.5rem;
}
</style>
""", unsafe_allow_html=True)

# Header
st.markdown("## 🔍 .NET Log Error Analyzer")
st.markdown("*Upload your log file and .cs source files — AI will find the error, locate the line, and suggest a fix.*")
st.divider()

# Sidebar
with st.sidebar:
    st.markdown("### ⚙️ Configuration")
    default_key = ""
    if hasattr(st, "secrets") and "GEMINI_API_KEY" in st.secrets:
        default_key = st.secrets["GEMINI_API_KEY"]
    api_key = st.text_input(
        "Gemini API Key", value=default_key, type="password",
        help="Get your key from https://aistudio.google.com/api-keys", placeholder="AIza..."
    )
    st.markdown("[🔑 Get API Key](https://aistudio.google.com/api-keys)")
    st.divider()
    st.markdown("**Model:** `gemini-2.5-flash`")
    st.markdown("**How it works:**")
    st.markdown("1. Upload log file\n2. Upload .cs source files\n3. AI finds error lines\n4. AI suggests fix")

# ── Helper Functions ──────────────────────────────────────────────────────────

def parse_log_errors(log_content):
    errors = []
    stack_pattern = re.compile(
        r'((?:ERROR|FATAL|Exception|Error)[^\n]*\n(?:.*\n)*?)'
        r'\s+at\s+[\w\.<>\+]+\([^)]*\)\s+in\s+([^\n:]+\.cs):line\s+(\d+)',
        re.MULTILINE
    )
    for m in stack_pattern.finditer(log_content):
        errors.append({
            "message": m.group(1).strip(),
            "file": m.group(2).strip(),
            "line": int(m.group(3)),
            "source": "stack_trace"
        })
    if not errors:
        generic = re.compile(r'(ERROR|FATAL|Exception)[^\n]*', re.IGNORECASE)
        for m in generic.finditer(log_content):
            errors.append({"message": m.group(0).strip(), "file": None, "line": None, "source": "generic"})
    return errors[:10]


def find_uploaded_file(filename, uploaded_files_dict):
    """Match log's filename against uploaded .cs files (basename match)."""
    if not filename:
        return None
    basename = os.path.basename(filename).lower()
    for name, content in uploaded_files_dict.items():
        if name.lower() == basename:
            return content
    return None


def get_code_context(file_lines, error_line, context=8):
    start = max(0, error_line - context - 1)
    end   = min(len(file_lines), error_line + context)
    return [(i + 1, file_lines[i].rstrip()) for i in range(start, end)]


def ask_gemini(api_key, error_msg, file_name, error_line, code_snippet):
    client = genai.Client(api_key=api_key)
    snippet_text = "\n".join(
        f"{'>>>' if ln == error_line else '   '} {ln:4d} | {text}"
        for ln, text in code_snippet
    ) if code_snippet else "(no source file uploaded)"

    prompt = f"""You are a senior .NET developer and debugging expert.

ERROR FROM LOG:
{error_msg}

SOURCE FILE: {file_name or 'Unknown'}
CODE AROUND ERROR (>>> marks the error line):
{snippet_text}

Your task:
1. Explain what caused this error in 2-3 sentences (plain English).
2. Show the exact fix with corrected code.
3. List any other things to check (e.g. null checks, missing usings, config issues).

Be concise and practical. Use markdown formatting."""

    chat = client.chats.create(
        model="gemini-2.5-flash",
        config={"system_instruction": "You are a .NET debugging assistant. Give brief cause, concrete fix, and extra checks. Use markdown."}
    )
    return chat.send_message(prompt).text


# ── File Upload Section ───────────────────────────────────────────────────────

st.markdown("### 📂 Step 1 — Upload Files")
st.markdown('<div class="upload-note">💡 <b>Streamlit Cloud runs on a server</b> — it cannot access files on your PC. Upload them directly here instead.</div>', unsafe_allow_html=True)

col1, col2 = st.columns(2)

with col1:
    st.markdown("**📄 Log File**")
    log_upload = st.file_uploader(
        "Upload your .log file", type=["log", "txt"],
        help="Your .NET application log file", label_visibility="collapsed"
    )

with col2:
    st.markdown("**📝 .cs Source Files** *(optional but recommended)*")
    cs_uploads = st.file_uploader(
        "Upload one or more .cs files", type=["cs"],
        accept_multiple_files=True,
        help="Upload the .cs files mentioned in the log stack trace",
        label_visibility="collapsed"
    )

analyze_btn = st.button("🚀 Analyze Errors", disabled=(log_upload is None))

# ── Analysis ──────────────────────────────────────────────────────────────────

if analyze_btn:
    if not api_key:
        st.error("⚠️ Please enter your Gemini API key in the sidebar.")
        st.stop()

    # Read uploaded log
    log_content = log_upload.read().decode("utf-8", errors="replace")
    st.success(f"✅ Log loaded — {len(log_content):,} characters")

    # Read uploaded .cs files into dict: {filename: [lines]}
    uploaded_cs = {}
    for f in (cs_uploads or []):
        text = f.read().decode("utf-8", errors="replace")
        uploaded_cs[f.name] = text.splitlines()
    if uploaded_cs:
        st.info(f"📁 {len(uploaded_cs)} source file(s) loaded: {', '.join(uploaded_cs.keys())}")

    # Parse errors
    with st.spinner("🔎 Parsing log for errors..."):
        errors = parse_log_errors(log_content)

    if not errors:
        st.warning("No errors found in the log file.")
        with st.expander("📄 Show raw log"):
            st.code(log_content[:3000])
        st.stop()

    st.markdown(f"### Found **{len(errors)}** error(s)")
    st.divider()

    for idx, err in enumerate(errors, 1):
        error_line = err["line"]
        with st.expander(f"🔴 Error #{idx} — {err['message'][:80]}...", expanded=(idx == 1)):

            # Error message
            st.markdown('<div class="badge">ERROR MESSAGE</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="error-card">{err["message"]}</div>', unsafe_allow_html=True)

            # Find matching uploaded .cs file
            file_lines = None
            file_label = err.get("file", "")
            if err["file"] and uploaded_cs:
                file_lines = find_uploaded_file(err["file"], uploaded_cs)
                if file_lines is not None:
                    st.success(f"📂 Matched: `{os.path.basename(err['file'])}` — Line **{error_line}**")
                else:
                    st.warning(f"⚠️ `{os.path.basename(err['file'])}` not uploaded — upload it above for code context.")
            elif err["file"] and not uploaded_cs:
                st.info(f"ℹ️ Upload `{os.path.basename(err['file'])}` above to see source code context.")

            # Code context
            code_snippet = []
            if file_lines is not None and error_line:
                try:
                    st.markdown('<div class="badge">SOURCE CODE CONTEXT</div>', unsafe_allow_html=True)
                    code_snippet = get_code_context(file_lines, error_line, context=8)
                    html_lines = []
                    for ln, text in code_snippet:
                        escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                        if ln == error_line:
                            html_lines.append(f'<span class="highlight-line">▶  {ln:4d} | {escaped}</span>')
                        else:
                            html_lines.append(f'   {ln:4d} | {escaped}')
                    st.markdown(
                        f'<div class="source-block">{"<br>".join(html_lines)}</div>',
                        unsafe_allow_html=True
                    )
                except Exception as e:
                    st.error(f"Could not read source file: {e}")

            # Gemini fix
            st.markdown("")
            st.markdown('<div class="badge">AI FIX SUGGESTION</div>', unsafe_allow_html=True)
            with st.spinner("🤖 Asking Gemini for fix..."):
                try:
                    fix = ask_gemini(api_key, err["message"], file_label, error_line, code_snippet)
                    st.markdown('<div class="fix-box">', unsafe_allow_html=True)
                    st.markdown(fix)
                    st.markdown('</div>', unsafe_allow_html=True)
                except Exception as e:
                    st.error(f"Gemini API error: {e}")

    st.divider()
    st.markdown("✅ **Analysis complete.**")

# ── Chat Follow-up ────────────────────────────────────────────────────────────
st.divider()
st.markdown("### 💬 Ask a Follow-up Question")

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

user_q = st.chat_input("e.g. Why does NullReferenceException happen? How do I add null checks?")
if user_q:
    if not api_key:
        st.error("Enter your Gemini API key in the sidebar first.")
    else:
        st.session_state.chat_history.append({"role": "user", "content": user_q})
        with st.chat_message("user"):
            st.markdown(user_q)
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    client = genai.Client(api_key=api_key)
                    chat = client.chats.create(
                        model="gemini-2.5-flash",
                        config={"system_instruction": "You are a .NET debugging expert. Answer concisely and practically."}
                    )
                    reply = chat.send_message(user_q)
                    answer = reply.text
                    st.markdown(answer)
                    st.session_state.chat_history.append({"role": "assistant", "content": answer})
                except Exception as e:
                    st.error(f"Error: {e}")
