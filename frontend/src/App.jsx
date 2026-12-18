import { useEffect, useRef, useState } from "react";
import { api, getToken, setToken } from "./api";

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  if (!authed) return <Auth onDone={() => setAuthed(true)} />;
  return (
    <Workspace
      onLogout={() => {
        setToken(null);
        setAuthed(false);
      }}
    />
  );
}

function Auth({ onDone }) {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const fn = mode === "login" ? api.login : api.register;
      const { access_token } = await fn(email, password);
      setToken(access_token);
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <form onSubmit={submit} className="auth-card">
        <h1>DocQA</h1>
        <p className="muted">Upload your documents and ask questions. Every answer cites its source.</p>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={8}
            maxLength={72}
            required
            autoComplete={mode === "login" ? "current-password" : "new-password"}
          />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          {busy ? "Please wait" : mode === "login" ? "Sign in" : "Create account"}
        </button>
        <button type="button" className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}
        </button>
      </form>
    </main>
  );
}

function Workspace({ onLogout }) {
  const [docs, setDocs] = useState([]);
  const [selected, setSelected] = useState(new Set());
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const fileRef = useRef(null);
  const endRef = useRef(null);

  const loadDocs = () => api.documents().then(setDocs).catch((e) => setError(e.message));
  useEffect(() => {
    loadDocs();
  }, []);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, asking]);

  async function onUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError("");
    try {
      await api.upload(file);
      await loadDocs();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      fileRef.current.value = "";
    }
  }

  async function onDelete(id) {
    setError("");
    try {
      await api.remove(id);
      setSelected((prev) => {
        const next = new Set(prev);
        next.delete(id);
        return next;
      });
      await loadDocs();
    } catch (err) {
      setError(err.message);
    }
  }

  function toggle(id) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  async function ask(e) {
    e.preventDefault();
    const q = question.trim();
    if (!q || asking) return;
    setQuestion("");
    setError("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setAsking(true);
    try {
      const res = await api.chat(q, selected.size ? [...selected] : null);
      setMessages((m) => [...m, { role: "assistant", text: res.answer, sources: res.sources }]);
    } catch (err) {
      setError(err.message);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="shell">
      <aside className="library">
        <header>
          <h1>DocQA</h1>
          <button className="link" onClick={onLogout}>Sign out</button>
        </header>
        <input ref={fileRef} type="file" accept=".pdf,.txt,.md" onChange={onUpload} hidden />
        <button className="primary" onClick={() => fileRef.current.click()} disabled={uploading}>
          {uploading ? "Indexing document" : "Upload document"}
        </button>
        <p className="muted small">
          {selected.size ? `Searching ${selected.size} selected` : "Searching all documents"}
        </p>
        <ul className="docs">
          {docs.length === 0 && <li className="muted small">No documents yet. Upload a PDF, TXT or MD file.</li>}
          {docs.map((d) => (
            <li key={d.id}>
              <label>
                <input type="checkbox" checked={selected.has(d.id)} onChange={() => toggle(d.id)} />
                <span className="name" title={d.filename}>{d.filename}</span>
              </label>
              <button className="link danger" onClick={() => onDelete(d.id)} aria-label={`Delete ${d.filename}`}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="chat">
        <div className="thread">
          {messages.length === 0 && (
            <p className="empty">Ask a question about your documents. Answers appear here with numbered sources.</p>
          )}
          {messages.map((m, i) =>
            m.role === "user" ? (
              <p key={i} className="q">{m.text}</p>
            ) : (
              <article key={i} className="a">
                <p>{m.text}</p>
                {m.sources?.length > 0 && (
                  <ol className="sources">
                    {m.sources.map((s) => (
                      <li key={s.index} value={s.index}>
                        <strong>{s.filename}, page {s.page}</strong>
                        <span>{s.snippet}...</span>
                      </li>
                    ))}
                  </ol>
                )}
              </article>
            )
          )}
          {asking && <p className="muted">Reading your documents...</p>}
          <div ref={endRef} />
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <form onSubmit={ask} className="composer">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about your documents"
            maxLength={2000}
            aria-label="Your question"
          />
          <button className="primary" disabled={asking || !question.trim()}>Ask</button>
        </form>
      </main>
    </div>
  );
}
