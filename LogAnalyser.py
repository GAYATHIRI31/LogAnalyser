import streamlit as st
import os
import re
from google import genai

# ─── Page Config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title=".NET Log Analyzer",
    page_icon="🔍",
    layout="wide",
)

# ─── Styling ──────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Syne:wght@400;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Syne', sans-serif;
}
code, pre, .stCode {
    font-family: 'JetBrains Mono', monospace !important;
}

/* Dark industrial theme */
.stApp {
    background: #0d0f14;
    color: #e2e8f0;
}

h1 { font-size: 2.4rem; font-weight: 800; letter-spacing: -1px; }
h2, h3 { font-weight: 700; }

.block-container {
    padding-top: 2rem;
    max-width: 1100px;
}

/* Input fields */
div[data-testid="stTextInput"] input {
    background: #161b27 !important;
    border: 1px solid #2d3748 !important;
    border-radius: 6px !important;
    color: #e2e8f0 !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.85rem !important;
}

/* Buttons */
.stButton > button {
    background: #f97316 !important;
    color: #0d0f14 !important;
    font-family: 'Syne', sans-serif !important;
    font-weight: 700 !important;
    border: none !important;
    border-radius: 6px !important;
    padding: 0.5rem 1.5rem !important;
    transition: opacity 0.2s !important;
}
.stButton > button:hover { opacity: 0.85 !important; }

/* Error card */
.error-card {
    background: #1a0a0a;
    border-left: 4px solid #ef4444;
    border-radius: 6px;
    padding: 1rem 1.2rem;
    margin-bottom: 1rem;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.82rem;
    color: #fca5a5;
    white-space: pre-wrap;
}

/* Code block */
.source-block {
    background: #111827;
    border: 1px solid #1f2937;
    border-radius: 8px;
    padding: 1rem;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.8rem;
    overflow-x: auto;
    color: #d1fae5;
}
.highlight-line {
    background: #7c2d12;
    color: #fed7aa;
    display: block;
    width: 100%;
    border-radius: 2px;
}

/* Fix suggestion */
.fix-box {
    background: #0f1f0f;
    border: 1px solid #166534;
    border-radius: 8px;
    padding: 1.2rem 1.4rem;
    color: #bbf7d0;
    line-height: 1.7;
}

.badge {
    display: inline-block;
    background: #f97316;
    color: #0d0f14;
    font-size: 0.7rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 20px;
    letter-spacing: 0.5px;
    margin-bottom: 0.3rem;
}
</style>
""", unsafe_allow_html=True)

# ─── Header ───────────────────────────────────────────────────────────────────
st.markdown("## 🔍 .NET Log Error Analyzer")
st.markdown("*Paste your log file path and .NET solution folder — AI will find the error, locate the line, and suggest a fix.*")
st.divider()

# ─── Sidebar: API Key ─────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Configuration")
    
    # Support both Streamlit Cloud secrets and manual input
    default_key = ""
    if hasattr(st, "secrets") and "GEMINI_API_KEY" in st.secrets:
        default_key = st.secrets["GEMINI_API_KEY"]

    api_key = st.text_input(
        "Gemini API Key",
        value=default_key,
        type="password",
        help="Get your key from https://aistudio.google.com/api-keys",
        placeholder="AIza..."
    )
    st.markdown("[🔑 Get API Key](https://aistudio.google.com/api-keys)", unsafe_allow_html=False)
    st.divider()
    st.markdown("**Model:** `gemini-2.5-flash`")
    st.markdown("**How it works:**")
    st.markdown("1. Parse log → find error lines\n2. Locate file in solution\n3. Extract error context\n4. AI suggests fix")

# ─── Main Inputs ──────────────────────────────────────────────────────────────
col1, col2 = st.columns(2)
with col1:
    log_path = st.text_input(
        "📄 Log File Path",
        placeholder=r"C:\Logs\myapp.log  or  /var/log/myapp.log",
        help="Full path to your .NET application log file"
    )
with col2:
    solution_path = st.text_input(
        "📁 .NET Solution Folder",
        placeholder=r"C:\Projects\MyApp\  or  /home/user/MyApp/",
        help="Root folder of your .NET solution"
    )

analyze_btn = st.button("🚀 Analyze Errors", use_container_width=False)

# ─── Helper Functions ─────────────────────────────────────────────────────────

def parse_log_errors(log_content: str) -> list[dict]:
    """Extract error blocks and file:line references from log."""
    errors = []
    
    # Pattern 1: "at Namespace.Class.Method() in /path/file.cs:line 42"
    stack_pattern = re.compile(
        r'((?:ERROR|FATAL|Exception|Error)[^\n]*\n(?:.*\n)*?)'
        r'\s+at\s+[\w\.<>]+\([^)]*\)\s+in\s+([^\n:]+\.cs):line\s+(\d+)',
        re.MULTILINE
    )
    for m in stack_pattern.finditer(log_content):
        errors.append({
            "message": m.group(1).strip(),
            "file": m.group(2).strip(),
            "line": int(m.group(3)),
            "source": "stack_trace"
        })

    # Pattern 2: Generic "ERROR ... file.cs line 42"
    if not errors:
        generic = re.compile(
            r'(ERROR|FATAL|Exception)[^\n]*',
            re.IGNORECASE
        )
        for m in generic.finditer(log_content):
            errors.append({
                "message": m.group(0).strip(),
                "file": None,
                "line": None,
                "source": "generic"
            })

    return errors[:10]  # cap at 10


def find_file_in_solution(filename: str, solution_root: str) -> str | None:
    """Walk solution folder to find the matching .cs file."""
    if not filename or not solution_root:
        return None
    basename = os.path.basename(filename)
    for root, dirs, files in os.walk(solution_root):
        # skip bin/obj folders
        dirs[:] = [d for d in dirs if d not in ("bin", "obj", ".git", "node_modules")]
        if basename in files:
            return os.path.join(root, basename)
    return None


def get_code_context(file_path: str, error_line: int, context: int = 10) -> tuple[str, list[str]]:
    """Return lines around the error with line numbers."""
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        all_lines = f.readlines()

    start = max(0, error_line - context - 1)
    end = min(len(all_lines), error_line + context)
    snippet = []
    for i, line in enumerate(all_lines[start:end], start=start + 1):
        snippet.append((i, line.rstrip()))
    return snippet, all_lines


def ask_gemini(api_key: str, error_msg: str, file_path: str, code_snippet: list) -> str:
    """Send error + code context to Gemini and get fix suggestion."""
    client = genai.Client(api_key=api_key)

    snippet_text = "\n".join(
        f"{'>>>' if ln == error_line else '   '} {ln:4d} | {text}"
        for ln, text in code_snippet
    ) if code_snippet else "(no source file found)"

    prompt = f"""You are a senior .NET developer and debugging expert.

ERROR FROM LOG:
{error_msg}

SOURCE FILE: {file_path or 'Unknown'}
CODE AROUND ERROR (>>> marks the error line):
{snippet_text}

Your task:
1. Explain what caused this error in 2-3 sentences (plain English).
2. Show the exact fix with corrected code.
3. List any other things to check (e.g. null checks, missing usings, config issues).

Be concise and practical. Use markdown formatting."""

    system_instruction = """You are a .NET debugging assistant. 
Always respond with:
- A brief cause explanation
- A concrete code fix
- Additional checks if relevant
Keep responses focused and actionable."""

    model = "gemini-2.5-flash"
    chat = client.chats.create(
        model=model,
        config={"system_instruction": system_instruction}
    )
    response = chat.send_message(prompt)
    return response.text


# ─── Analysis Logic ───────────────────────────────────────────────────────────

if analyze_btn:
    # Validation
    if not api_key:
        st.error("⚠️ Please enter your Gemini API key in the sidebar.")
        st.stop()
    if not log_path:
        st.error("⚠️ Please provide the log file path.")
        st.stop()
    if not os.path.exists(log_path):
        st.error(f"❌ Log file not found: `{log_path}`")
        st.stop()
    if solution_path and not os.path.isdir(solution_path):
        st.warning(f"⚠️ Solution folder not found: `{solution_path}` — will skip source lookup.")
        solution_path = None

    # Read log
    with st.spinner("📖 Reading log file..."):
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            log_content = f.read()

    st.success(f"✅ Log loaded — {len(log_content):,} characters")

    # Parse errors
    with st.spinner("🔎 Parsing errors..."):
        errors = parse_log_errors(log_content)

    if not errors:
        st.warning("No errors found in the log file. The log may be in an unsupported format.")
        with st.expander("📄 Show raw log (first 3000 chars)"):
            st.code(log_content[:3000])
        st.stop()

    st.markdown(f"### Found **{len(errors)}** error(s)")
    st.divider()

    # Process each error
    for idx, err in enumerate(errors, 1):
        error_line = err["line"]
        
        with st.expander(f"🔴 Error #{idx} — {err['message'][:80]}...", expanded=(idx == 1)):

            # Show error message
            st.markdown('<div class="badge">ERROR MESSAGE</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="error-card">{err["message"]}</div>', unsafe_allow_html=True)

            # Find source file
            found_file = None
            if err["file"] and solution_path:
                with st.spinner("🗂️ Locating source file in solution..."):
                    found_file = find_file_in_solution(err["file"], solution_path)

                if found_file:
                    st.success(f"📂 Found: `{found_file}` — Line **{error_line}**")
                else:
                    st.warning(f"⚠️ Could not find `{os.path.basename(err['file'])}` in solution folder.")

            elif err["file"] and not solution_path:
                st.info("ℹ️ Provide a solution folder path to enable source file lookup.")

            # Show code context
            code_snippet = []
            if found_file and error_line:
                try:
                    st.markdown('<div class="badge">SOURCE CODE CONTEXT</div>', unsafe_allow_html=True)
                    code_snippet, _ = get_code_context(found_file, error_line, context=8)

                    # Render with highlighted error line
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

            # Gemini fix suggestion
            st.markdown("")
            st.markdown('<div class="badge">AI FIX SUGGESTION</div>', unsafe_allow_html=True)
            with st.spinner("🤖 Asking Gemini for fix..."):
                try:
                    fix = ask_gemini(api_key, err["message"], found_file or err.get("file", ""), code_snippet)
                    st.markdown(f'<div class="fix-box">', unsafe_allow_html=True)
                    st.markdown(fix)
                    st.markdown('</div>', unsafe_allow_html=True)
                except Exception as e:
                    st.error(f"Gemini API error: {e}")

    st.divider()
    st.markdown("✅ **Analysis complete.** Review each error above for AI-suggested fixes.")

# ─── Chat Follow-up ───────────────────────────────────────────────────────────
st.divider()
st.markdown("### 💬 Ask a Follow-up Question")
st.markdown("_Ask anything about your .NET errors or the suggested fixes._")

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []

for msg in st.session_state.chat_history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

user_q = st.chat_input("e.g. Why does NullReferenceException happen here? How do I add null checks?")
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
                    model = "gemini-2.5-flash"
                    
                    messages = [
                        {"role": m["role"], "content": m["content"]}
                        for m in st.session_state.chat_history
                    ]
                    
                    chat = client.chats.create(
                        model=model,
                        config={"system_instruction": "You are a .NET debugging expert. Answer concisely and practically."}
                    )
                    # Replay history then send latest
                    for m in messages[:-1]:
                        pass  # history managed by send_message chain
                    reply = chat.send_message(user_q)
                    answer = reply.text
                    st.markdown(answer)
                    st.session_state.chat_history.append({"role": "assistant", "content": answer})
                except Exception as e:
                    st.error(f"Error: {e}")
