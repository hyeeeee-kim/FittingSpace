from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

_UI_HTML = """<!doctype html>
<html lang=\"en\">
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>FittingSpace Logging PoC</title>
  <style>
    :root {
      --bg-1: #0f172a;
      --bg-2: #1e293b;
      --bg-3: #0b1020;
      --card: rgba(15, 23, 42, 0.78);
      --line: rgba(148, 163, 184, 0.28);
      --txt: #e2e8f0;
      --muted: #94a3b8;
      --ok: #34d399;
      --warn: #f59e0b;
      --btn-a: #22d3ee;
      --btn-b: #14b8a6;
      --btn-c: #60a5fa;
      --danger: #f87171;
      --radius: 18px;
      --shadow: 0 22px 44px rgba(2, 6, 23, 0.45);
    }

    * {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      min-height: 100vh;
      font-family: \"Space Grotesk\", \"Pretendard Variable\", \"Noto Sans KR\", sans-serif;
      color: var(--txt);
      background:
        radial-gradient(50rem 28rem at 8% -15%, rgba(34, 211, 238, 0.24), transparent 60%),
        radial-gradient(42rem 22rem at 85% 0%, rgba(16, 185, 129, 0.18), transparent 62%),
        linear-gradient(155deg, var(--bg-1) 0%, var(--bg-2) 42%, var(--bg-3) 100%);
      display: grid;
      place-items: center;
      padding: 24px;
    }

    .shell {
      width: min(1020px, 100%);
      border: 1px solid var(--line);
      border-radius: calc(var(--radius) + 4px);
      background: var(--card);
      box-shadow: var(--shadow);
      backdrop-filter: blur(10px);
      overflow: hidden;
      animation: fadeIn 420ms ease;
    }

    .hero {
      padding: 22px 24px;
      border-bottom: 1px solid var(--line);
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
    }

    .title {
      margin: 0;
      font-size: clamp(1.2rem, 2.8vw, 1.9rem);
      font-weight: 700;
      letter-spacing: 0.01em;
    }

    .subtitle {
      margin: 6px 0 0;
      color: var(--muted);
      font-size: 0.95rem;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      border: 1px solid rgba(52, 211, 153, 0.45);
      color: #d1fae5;
      background: rgba(16, 185, 129, 0.14);
      border-radius: 999px;
      padding: 8px 12px;
      font-size: 0.85rem;
    }

    .dot {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      background: var(--ok);
      box-shadow: 0 0 0 6px rgba(52, 211, 153, 0.12);
    }

    .grid {
      display: grid;
      grid-template-columns: 1.2fr 0.95fr;
      gap: 0;
    }

    .pane {
      padding: 20px;
    }

    .pane + .pane {
      border-left: 1px solid var(--line);
    }

    .block {
      margin-bottom: 16px;
      animation: rise 320ms ease;
    }

    label {
      display: block;
      margin-bottom: 8px;
      font-weight: 600;
      font-size: 0.89rem;
      color: #cbd5e1;
    }

    input, textarea {
      width: 100%;
      border-radius: 12px;
      border: 1px solid rgba(148, 163, 184, 0.38);
      background: rgba(15, 23, 42, 0.72);
      color: var(--txt);
      padding: 11px 12px;
      font: inherit;
      outline: none;
      transition: border-color 0.18s ease, box-shadow 0.18s ease;
    }

    input:focus, textarea:focus {
      border-color: rgba(34, 211, 238, 0.8);
      box-shadow: 0 0 0 4px rgba(34, 211, 238, 0.12);
    }

    textarea {
      min-height: 102px;
      resize: vertical;
    }

    .row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }

    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }

    button {
      border: 0;
      border-radius: 12px;
      color: #062233;
      font-weight: 700;
      font-size: 0.92rem;
      padding: 11px 15px;
      cursor: pointer;
      transition: transform 0.12s ease, filter 0.2s ease;
    }

    button:hover {
      transform: translateY(-1px);
      filter: brightness(1.04);
    }

    button:disabled {
      opacity: 0.6;
      cursor: not-allowed;
      transform: none;
    }

    .primary {
      background: linear-gradient(120deg, var(--btn-a), var(--btn-b));
    }

    .secondary {
      background: linear-gradient(120deg, #93c5fd, var(--btn-c));
    }

    .danger {
      background: linear-gradient(120deg, #fecaca, var(--danger));
      color: #350c0c;
    }

    .hint {
      margin: 10px 0 0;
      color: var(--muted);
      font-size: 0.82rem;
      line-height: 1.45;
    }

    .panel-title {
      margin: 0 0 12px;
      font-size: 1rem;
      letter-spacing: 0.01em;
    }

    .card {
      border: 1px solid var(--line);
      border-radius: 13px;
      background: rgba(2, 6, 23, 0.42);
      padding: 12px;
      margin-bottom: 12px;
    }

    pre {
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      color: #dbeafe;
      font-size: 0.83rem;
      line-height: 1.5;
      font-family: \"Cascadia Code\", \"JetBrains Mono\", Consolas, monospace;
      max-height: 360px;
      overflow: auto;
    }

    .status {
      margin: 0;
      font-size: 0.9rem;
      color: #bae6fd;
    }

    .status.err {
      color: #fecaca;
    }

    @media (max-width: 920px) {
      .grid {
        grid-template-columns: 1fr;
      }

      .pane + .pane {
        border-left: 0;
        border-top: 1px solid var(--line);
      }

      .row {
        grid-template-columns: 1fr;
      }
    }

    @keyframes fadeIn {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }

    @keyframes rise {
      from { opacity: 0; transform: translateY(8px); }
      to { opacity: 1; transform: translateY(0); }
    }
  </style>
</head>
<body>
  <main class=\"shell\">
    <section class=\"hero\">
      <div>
        <h1 class=\"title\">FittingSpace Logging PoC Console</h1>
        <p class=\"subtitle\">Send mock chat events and preview metrics in one screen.</p>
      </div>
      <div class=\"badge\"><span class=\"dot\"></span> FastAPI + Azure Blob</div>
    </section>

    <section class=\"grid\">
      <div class=\"pane\">
        <div class=\"block\">
          <label for=\"message\">Message</label>
          <textarea id=\"message\" placeholder=\"Try: 안녕하세요 또는 hello\">안녕하세요</textarea>
        </div>

        <div class=\"row block\">
          <div>
            <label for=\"userId\">User ID (optional)</label>
            <input id=\"userId\" type=\"text\" placeholder=\"demo-user\" />
          </div>
          <div>
            <label for=\"sessionId\">Session ID (optional)</label>
            <input id=\"sessionId\" type=\"text\" placeholder=\"auto-create when empty\" />
          </div>
        </div>

        <div class=\"block\">
          <label for=\"apiKey\">X-API-Key (optional if AUTH_ENABLED=false)</label>
          <input id=\"apiKey\" type=\"password\" placeholder=\"demo-key\" />
        </div>

        <div class=\"actions block\">
          <button id=\"sendBtn\" class=\"primary\">Send /chat</button>
          <button id=\"metricsBtn\" class=\"secondary\">Load /metrics/basic</button>
          <button id=\"clearBtn\" class=\"danger\">Clear Output</button>
        </div>

        <p class=\"hint\">Safety: This UI sends only the message to API. Stored events keep metadata only (length, language, tokens), not raw text.</p>
      </div>

      <div class=\"pane\">
        <h2 class=\"panel-title\">Live Output</h2>

        <div class=\"card\">
          <p id=\"status\" class=\"status\">Ready.</p>
        </div>

        <div class=\"card\">
          <label>Chat Response</label>
          <pre id=\"chatResult\">(no response yet)</pre>
        </div>

        <div class=\"card\">
          <label>Basic Metrics</label>
          <pre id=\"metricsResult\">(no metrics yet)</pre>
        </div>
      </div>
    </section>
  </main>

  <script>
    const messageEl = document.getElementById('message');
    const userIdEl = document.getElementById('userId');
    const sessionIdEl = document.getElementById('sessionId');
    const apiKeyEl = document.getElementById('apiKey');

    const sendBtn = document.getElementById('sendBtn');
    const metricsBtn = document.getElementById('metricsBtn');
    const clearBtn = document.getElementById('clearBtn');

    const statusEl = document.getElementById('status');
    const chatResultEl = document.getElementById('chatResult');
    const metricsResultEl = document.getElementById('metricsResult');

    const API_KEY_STORAGE = 'fspoc_api_key';
    const cachedApiKey = localStorage.getItem(API_KEY_STORAGE);
    if (cachedApiKey) {
      apiKeyEl.value = cachedApiKey;
    }

    apiKeyEl.addEventListener('change', () => {
      const value = apiKeyEl.value.trim();
      if (value) {
        localStorage.setItem(API_KEY_STORAGE, value);
      } else {
        localStorage.removeItem(API_KEY_STORAGE);
      }
    });

    function setStatus(message, isError = false) {
      statusEl.textContent = message;
      statusEl.classList.toggle('err', isError);
    }

    function pretty(value) {
      return JSON.stringify(value, null, 2);
    }

    function buildHeaders() {
      const headers = { 'Content-Type': 'application/json' };
      const key = apiKeyEl.value.trim();
      if (key) {
        headers['X-API-Key'] = key;
      }
      return headers;
    }

    function buildChatPayload() {
      const payload = { message: messageEl.value };
      const userId = userIdEl.value.trim();
      const sessionId = sessionIdEl.value.trim();
      if (userId) payload.user_id = userId;
      if (sessionId) payload.session_id = sessionId;
      return payload;
    }

    async function callChat() {
      const payload = buildChatPayload();
      if (!payload.message || !payload.message.trim()) {
        setStatus('Message is required.', true);
        return;
      }

      sendBtn.disabled = true;
      setStatus('Calling /chat ...');

      try {
        const response = await fetch('/chat', {
          method: 'POST',
          headers: buildHeaders(),
          body: JSON.stringify(payload),
        });

        const body = await response.json().catch(() => ({}));

        if (!response.ok) {
          setStatus('Chat request failed: HTTP ' + response.status, true);
          chatResultEl.textContent = pretty(body);
          return;
        }

        chatResultEl.textContent = pretty(body);
        setStatus('Chat request succeeded. trace_id=' + body.trace_id);
      } catch (error) {
        setStatus('Network error while calling /chat.', true);
        chatResultEl.textContent = String(error);
      } finally {
        sendBtn.disabled = false;
      }
    }

    async function loadMetrics() {
      metricsBtn.disabled = true;
      setStatus('Loading /metrics/basic ...');

      try {
        const response = await fetch('/metrics/basic');
        const body = await response.json().catch(() => ({}));

        if (!response.ok) {
          setStatus('Metrics request failed: HTTP ' + response.status, true);
          metricsResultEl.textContent = pretty(body);
          return;
        }

        metricsResultEl.textContent = pretty(body);
        setStatus('Metrics updated.');
      } catch (error) {
        setStatus('Network error while loading metrics.', true);
        metricsResultEl.textContent = String(error);
      } finally {
        metricsBtn.disabled = false;
      }
    }

    function clearOutput() {
      chatResultEl.textContent = '(no response yet)';
      metricsResultEl.textContent = '(no metrics yet)';
      setStatus('Output cleared.');
    }

    sendBtn.addEventListener('click', callChat);
    metricsBtn.addEventListener('click', loadMetrics);
    clearBtn.addEventListener('click', clearOutput);
  </script>
</body>
</html>
"""


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
@router.get("/ui", response_class=HTMLResponse, include_in_schema=False)
async def ui_page() -> HTMLResponse:
    return HTMLResponse(content=_UI_HTML)
