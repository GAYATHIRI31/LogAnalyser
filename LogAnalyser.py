import streamlit as st
import os
import re
import zipfile
import tempfile
from google import genai

# ── Page Config ───────────────────────────────────────────────────────────────
st.set_page_config(page_title=".NET Log Analyzer", page_icon="🔍", layout="wide")

# ── Styling ───────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Syne:wght@400;700;800&display=swap');
html, body, [class*="css"] { font-family: 'Syne', sans-serif; }
code, pre { font-family: 'JetBrains Mono', monospace !important; }
.stApp { background: #0d0f14; color: #e2e8f0; }
.block-container { padding-top: 2rem; max-width: 1100px; }
h2, h3 { font-weight: 700; }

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
.stButton > button:disabled { opacity: 0.4 !important; cursor: not-allowed !important; }

.error-card {
    background: #1a0a0a; border-left: 4px solid #ef4444; border-radius: 6px;
    padding: 1rem 1.2rem; margin-bottom: 1rem;
    font-family: 'JetBrains Mono', monospace; font-size: 0.82rem;
    color: #fca5a5; white-space: pre-wrap;
}
.source-block {
    background: #111827; border: 1px solid #1f2937; border-radius: 8px;
    padding: 1rem; font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem; overflow-x: auto; color: #d1fae5; line-height: 1.6;
}
.highlight-line {
    background: #7c2d12; color: #fed7aa;
    display: block; width: 100%; border-radius: 2px; padding: 1px 0;
}
.fix-box {
    background: #0f1f0f; border: 1px solid #166534; border-radius: 8px;
    padding: 1.2rem 1.4rem; color: #bbf7d0; line-height: 1.7;
}
.badge {
    display: inline-block; background: #f97316; color: #0d0f14;
    font-size: 0.7rem; font-weight: 700; padding: 2px 10px;
    border-radius: 20px; letter-spacing: 0.5px; margin-bottom: 0.5rem;
}
.info-box {
    background: #0f172a; border: 1px dashed #334155; border-radius: 8px;
    padding: 0.9rem 1.1rem; color: #94a3b8; font-size: 0.84rem; margin-bottom: 1rem;
}
.tree-box {
    background: #111827; border: 1px solid #1e293b; border-radius: 8px;
    padding: 0.8rem 1rem; font-family: 'JetBrains Mono', monospace;
    font-size: 0.78rem; color: #7dd3fc; max-height: 220px; overflow-y: auto;
}
</style>
""", unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────
st.markdown("## 🔍 .NET Log Error Analyzer")
st.markdown("*Upload your log file and ShopApp ZIP — AI finds the error, highlights the exact line, and suggests a fix.*")
st.divider()

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Configuration")
    default_key = ""
    if hasattr(st, "secrets") and "GEMINI_API_KEY" in st.secrets:
        default_key = st.secrets["GEMINI_API_KEY"]
    api_key = st.text_input(
        "Gemini API Key", value=default_key, type="password",
        help="Get your key from https://aistudio.google.com/api-keys",
        placeholder="AIza..."
    )
    st.markdown("[🔑 Get API Key](https://aistudio.google.com/api-keys)")
    st.divider()
    st.markdown("**Model:** `gemini-2.5-flash`")
    st.markdown("**Steps:**")
    st.markdown("1. Upload `.log` file\n2. Upload ShopApp `.zip`\n3. Click Analyze\n4. Get AI fix suggestions")
    st.divider()
    st.markdown("**Tip — create the ZIP:**")
    st.code("# Windows: right-click ShopApp folder\n# → Send to → Compressed (zipped) folder\n\n# Or in terminal:\nzip -r ShopApp.zip ShopApp/", language="bash")

# ── Helper Functions ──────────────────────────────────────────────────────────

def parse_log_errors(log_content):
    errors = []
    stack_pattern = re.compile(
        r'((?:ERROR|FATAL|Exception|Error)[^\n]*\n(?:.*\n)*?)'
        r'\s+at\s+[\w\.<>\+]+\([^)]*\)\s+in\s+([^\n:]+\.cs):line\s+(\d+)',
        re.MULTILINE
    )
    seen = set()
    for m in stack_pattern.finditer(log_content):
        key = (os.path.basename(m.group(2).strip()), int(m.group(3)))
        if key not in seen:
            seen.add(key)
            errors.append({
                "message": m.group(1).strip(),
                "file": m.group(2).strip(),
                "line": int(m.group(3)),
            })
    # Fallback: generic ERROR lines
    if not errors:
        for m in re.finditer(r'(ERROR|FATAL|Exception)[^\n]*', log_content, re.IGNORECASE):
            errors.append({"message": m.group(0).strip(), "file": None, "line": None})
    return errors[:10]


def extract_zip_to_temp(zip_bytes):
    """Extract ZIP bytes to a temp directory. Returns the temp dir path."""
    tmp = tempfile.mkdtemp()
    zip_path = os.path.join(tmp, "upload.zip")
    with open(zip_path, "wb") as f:
        f.write(zip_bytes)
    with zipfile.ZipFile(zip_path, "r") as z:
        z.extractall(tmp)
    os.remove(zip_path)
    return tmp


def build_file_tree(root):
    """Build a dict of {basename_lower: full_path} for all .cs files."""
    cs_map = {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ("bin", "obj", ".git", "packages", "node_modules")]
        for fname in files:
            if fname.endswith(".cs"):
                cs_map[fname.lower()] = os.path.join(dirpath, fname)
    return cs_map


def get_tree_display(root):
    """Return a text tree of the extracted folder."""
    lines = []
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted([d for d in dirs if d not in ("bin", "obj", ".git", "packages")])
        level = dirpath.replace(root, "").count(os.sep)
        indent = "  " * level
        folder = os.path.basename(dirpath)
        if level == 0:
            lines.append(f"📁 {folder}/")
        else:
            lines.append(f"{indent}📁 {folder}/")
        for f in sorted(files):
            ext = os.path.splitext(f)[1]
            icon = "📄" if ext == ".cs" else ("📋" if ext in (".log",".txt") else "📦" if ext == ".json" else "📝")
            lines.append(f"{indent}  {icon} {f}")
    return "\n".join(lines[:80])  # cap display at 80 lines


def find_cs_file(log_file_path, cs_map):
    """Find a .cs file in cs_map by matching the basename from the log path."""
    if not log_file_path:
        return None
    basename = os.path.basename(log_file_path).lower()
    return cs_map.get(basename)


def get_code_context(file_path, error_line, context=8):
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        all_lines = f.readlines()
    start = max(0, error_line - context - 1)
    end   = min(len(all_lines), error_line + context)
    return [(i + 1, all_lines[i].rstrip()) for i in range(start, end)]


def ask_gemini(api_key, error_msg, file_name, error_line, code_snippet):
    client = genai.Client(api_key=api_key)
    snippet_text = "\n".join(
        f"{'>>>' if ln == error_line else '   '} {ln:4d} | {text}"
        for ln, text in code_snippet
    ) if code_snippet else "(no source file found — fix based on error message only)"

    prompt = f"""You are a senior .NET developer and debugging expert.

ERROR FROM LOG:
{error_msg}

SOURCE FILE: {file_name or 'Unknown'}
CODE AROUND ERROR (>>> marks the error line):
{snippet_text}

Your task:
1. Explain what caused this error in 2-3 sentences (plain English).
2. Show the exact fix with corrected code snippet.
3. List any other things to check (null checks, missing config, DB migration, etc.).

Be concise and practical. Use markdown formatting."""

    chat = client.chats.create(
        model="gemini-2.5-flash",
        config={"system_instruction": (
            "You are a .NET debugging assistant. "
            "Always respond with: brief cause, concrete code fix, and extra checks. "
            "Use markdown. Be direct and practical."
        )}
    )
    return chat.send_message(prompt).text


# ── Upload Section ────────────────────────────────────────────────────────────

st.markdown("### 📂 Step 1 — Upload Files")

st.markdown("""
<div class="info-box">
💡 <b>Streamlit Cloud runs on a remote server</b> — it cannot read files from your PC path like
<code>C:\\Users\\...</code>. Upload your files directly using the uploaders below.
</div>
""", unsafe_allow_html=True)

col1, col2 = st.columns(2)

with col1:
    st.markdown("**📄 Log File** (`.log` or `.txt`)")
    log_upload = st.file_uploader(
        "log", type=["log", "txt"], label_visibility="collapsed",
        help="Your .NET application log file"
    )
    if log_upload:
        st.success(f"✅ {log_upload.name} ({log_upload.size:,} bytes)")

with col2:
    st.markdown("**📦 ShopApp ZIP** (your complete solution folder zipped)")
    zip_upload = st.file_uploader(
        "zip", type=["zip"], label_visibility="collapsed",
        help="Zip your entire ShopApp folder and upload it here"
    )
    if zip_upload:
        st.success(f"✅ {zip_upload.name} ({zip_upload.size:,} bytes)")

st.markdown("")

# Show extracted file tree when ZIP is uploaded
if zip_upload and "extracted_root" not in st.session_state:
    with st.spinner("📦 Extracting ZIP..."):
        root = extract_zip_to_temp(zip_upload.read())
        st.session_state["extracted_root"] = root
        st.session_state["cs_map"] = build_file_tree(root)
        st.session_state["tree_display"] = get_tree_display(root)

if zip_upload and "extracted_root" in st.session_state:
    cs_count = len(st.session_state["cs_map"])
    with st.expander(f"📁 Extracted — {cs_count} .cs file(s) found", expanded=False):
        st.markdown(f'<div class="tree-box">{st.session_state["tree_display"]}</div>', unsafe_allow_html=True)

# Clear extracted state if ZIP is removed
if not zip_upload:
    for k in ["extracted_root", "cs_map", "tree_display"]:
        st.session_state.pop(k, None)

st.markdown("")
analyze_btn = st.button("🚀 Analyze Errors", disabled=(log_upload is None))

# ── Analysis ──────────────────────────────────────────────────────────────────

if analyze_btn:
    if not api_key:
        st.error("⚠️ Please enter your Gemini API key in the sidebar.")
        st.stop()

    log_content = log_upload.read().decode("utf-8", errors="replace")
    cs_map = st.session_state.get("cs_map", {})

    st.success(f"✅ Log loaded — {len(log_content):,} characters | {len(cs_map)} .cs files available")

    with st.spinner("🔎 Parsing log for errors..."):
        errors = parse_log_errors(log_content)

    if not errors:
        st.warning("No errors found in the log. Check that your log contains stack traces.")
        with st.expander("📄 Raw log (first 3000 chars)"):
            st.code(log_content[:3000])
        st.stop()

    st.markdown(f"### Found **{len(errors)}** unique error(s)")
    st.divider()

    for idx, err in enumerate(errors, 1):
        error_line = err["line"]
        label = os.path.basename(err["file"]) if err["file"] else "Unknown file"

        with st.expander(f"🔴 Error #{idx} — {label} : line {error_line}", expanded=(idx == 1)):

            # Error message
            st.markdown('<div class="badge">ERROR MESSAGE</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="error-card">{err["message"]}</div>', unsafe_allow_html=True)

            # Find .cs file in extracted ZIP
            found_path = None
            if err["file"] and cs_map:
                found_path = find_cs_file(err["file"], cs_map)
                if found_path:
                    rel = os.path.relpath(found_path, st.session_state["extracted_root"])
                    st.success(f"📂 Found: `{rel}` — Line **{error_line}**")
                else:
                    st.warning(f"⚠️ `{label}` not found in ZIP. Make sure the ZIP contains the full solution.")
            elif err["file"] and not cs_map:
                st.info("ℹ️ Upload the ShopApp ZIP above to see source code context.")

            # Code context with highlighted line
            code_snippet = []
            if found_path and error_line:
                try:
                    st.markdown('<div class="badge">SOURCE CODE CONTEXT</div>', unsafe_allow_html=True)
                    code_snippet = get_code_context(found_path, error_line, context=8)
                    html_lines = []
                    for ln, text in code_snippet:
                        escaped = (text.replace("&", "&amp;")
                                       .replace("<", "&lt;")
                                       .replace(">", "&gt;"))
                        if ln == error_line:
                            html_lines.append(
                                f'<span class="highlight-line">▶  {ln:4d} | {escaped}</span>'
                            )
                        else:
                            html_lines.append(f'   {ln:4d} | {escaped}')
                    st.markdown(
                        f'<div class="source-block">{"<br>".join(html_lines)}</div>',
                        unsafe_allow_html=True
                    )
                except Exception as e:
                    st.error(f"Could not read source file: {e}")

            # Gemini fix suggestion
            st.markdown("")
            st.markdown('<div class="badge">AI FIX SUGGESTION</div>', unsafe_allow_html=True)
            with st.spinner("🤖 Asking Gemini for fix..."):
                try:
                    fix = ask_gemini(
                        api_key,
                        err["message"],
                        err.get("file", ""),
                        error_line,
                        code_snippet
                    )
                    st.markdown('<div class="fix-box">', unsafe_allow_html=True)
                    st.markdown(fix)
                    st.markdown('</div>', unsafe_allow_html=True)
                except Exception as e:
                    st.error(f"Gemini API error: {e}")

    st.divider()
    st.success("✅ Analysis complete. Review each error above for AI-suggested fixes.")

# ── Chat Follow-up ────────────────────────────────────────────────────────────
st.divider()
st.markdown("### 💬 Ask a Follow-up Question")

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

user_q = st.chat_input("e.g. Why does NullReferenceException happen? How do I add a null check?")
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
                    answer = chat.send_message(user_q).text
                    st.markdown(answer)
                    st.session_state.chat_history.append({"role": "assistant", "content": answer})
                except Exception as e:
                    st.error(f"Error: {e}")
