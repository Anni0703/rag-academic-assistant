import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import ChatView from "./components/ChatView.jsx";
import DocumentsView from "./components/DocumentsView.jsx";
import Icon from "./components/icons.jsx";

const PROVIDER_NAMES = { groq: "Groq", gemini: "Gemini", openai: "OpenAI", ollama: "Ollama" };

function LlmStatus({ llm }) {
  if (!llm) return null;
  return llm.ready ? (
    <span className="status-pill is-ok" title="Answers are written by this language model from retrieved passages">
      <span className="dot" aria-hidden="true" />
      {llm.model} on {PROVIDER_NAMES[llm.provider] || llm.provider}
    </span>
  ) : (
    <span className="status-pill is-warn" title={llm.reason}>
      <span className="dot" aria-hidden="true" />
      Passages only, no LLM connected
    </span>
  );
}

function Logo() {
  return (
    <svg className="brand-mark" viewBox="0 0 40 40" aria-hidden="true">
      <rect width="40" height="40" rx="12" fill="#16213E" />
      <circle cx="27" cy="13" r="5" fill="#FFB703" />
      <path d="M5 31 L15 16 L20 23 L25 17 L35 31 Z" fill="#4C63D2" />
      <path d="M13.2 18.7 L15 16 L17.1 19.2 L15.6 18.6 L15 19.6 Z" fill="#fff" />
      <path d="M5 31 Q14 26 22 29 T35 30 L35 31 Z" fill="#12805A" />
      <path d="M8 34.5h24" stroke="#E11D48" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export default function App() {
  const [view, setView] = useState("ask");
  const [health, setHealth] = useState(null);
  const [meta, setMeta] = useState({ categories: [], allowed_extensions: [], max_file_mb: 25 });
  const [offline, setOffline] = useState(false);

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health());
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    api.meta().then(setMeta).catch(() => {});
    refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    const t = setInterval(refreshHealth, health?.ready ? 30000 : 2000);
    return () => clearInterval(t);
  }, [health?.ready, refreshHealth]);

  const kb = health?.knowledge_base;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <Logo />
          <div>
            <h1 className="brand-title">Academic Query Assistant</h1>
            <p className="brand-sub">{health?.institution || meta.institution || ""}</p>
          </div>
        </div>

        <nav className="tabs" aria-label="Main">
          <button className={`tab ${view === "ask" ? "is-active" : ""}`} onClick={() => setView("ask")}>
            <Icon name="sparkle" size={16} /> Ask
          </button>
          <button className={`tab ${view === "documents" ? "is-active" : ""}`} onClick={() => setView("documents")}>
            <Icon name="folder" size={16} /> Documents
            {kb ? <span className="tab-count">{kb.documents}</span> : null}
          </button>
        </nav>

        <div className="status"><LlmStatus llm={health?.llm} /></div>
      </header>

      {offline && (
        <div className="banner banner-error" role="alert">
          The server isn't responding. Start it with <code>python run.py</code>, then reload this page.
        </div>
      )}
      {!offline && health && !health.ready && (
        <div className="banner" role="status">
          <span className="spinner" aria-hidden="true" /> Preparing the knowledge base. {health.message}
        </div>
      )}

      <main className="main">
        {view === "ask" ? (
          <ChatView meta={meta} health={health} onOpenDocuments={() => setView("documents")} />
        ) : (
          <DocumentsView meta={meta} health={health} onChanged={refreshHealth} />
        )}
      </main>
    </div>
  );
}
