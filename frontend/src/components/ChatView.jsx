import { useEffect, useRef, useState } from "react";
import { api, categoryMeta } from "../api.js";
import AnswerBody from "./AnswerBody.jsx";
import Composer from "./Composer.jsx";
import Hero from "./Hero.jsx";
import Icon from "./icons.jsx";
import Pipeline from "./Pipeline.jsx";
import SourceList from "./SourceList.jsx";

let nextId = 1;

function HowItWasMade({ msg, health }) {
  const llm = msg.mode === "llm";
  return (
    <details className="how">
      <summary>How this answer was made</summary>
      <ol className="how-steps">
        <li>Your question was turned into a 384-number meaning vector ({health?.embedding_model?.split("|")[0].split("/").pop() || "embedding model"}).</li>
        <li>FAISS compared it with {msg.searched ?? "all"} passages from the official documents.</li>
        <li>
          Best match scored {msg.top_score?.toFixed(2)}; passages below the 0.25 relevance threshold were ignored, leaving{" "}
          {msg.sources.length} source{msg.sources.length === 1 ? "" : "s"}.
        </li>
        <li>
          {llm
            ? `${msg.model} wrote the answer using only those passages, citing each one.`
            : "No language model is connected, so the matching passages are shown directly."}
        </li>
      </ol>
    </details>
  );
}

function AnswerActions({ msg, onAsk, busy }) {
  const [copied, setCopied] = useState(false);
  const [vote, setVote] = useState(null);
  const related = msg.sources?.length
    ? categoryMeta(msg.sources[0].category).questions.filter((q) => q !== msg.question).slice(0, 3)
    : [];

  async function copy() {
    try {
      await navigator.clipboard.writeText(msg.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard not available */
    }
  }

  async function rate(helpful) {
    setVote(helpful);
    if (msg.query_id) api.feedback(msg.query_id, helpful).catch(() => {});
  }

  return (
    <>
      <div className="answer-actions">
        <button type="button" className="pill-btn" onClick={copy}>
          <Icon name={copied ? "check" : "copy"} size={15} /> {copied ? "Copied" : "Copy"}
        </button>
        <span className="vote" role="group" aria-label="Was this helpful?">
          <button type="button" className={`pill-btn vote-up ${vote === true ? "is-on" : ""}`} onClick={() => rate(true)} aria-pressed={vote === true} aria-label="Helpful">
            <Icon name="thumbUp" size={15} />
          </button>
          <button type="button" className={`pill-btn vote-down ${vote === false ? "is-on" : ""}`} onClick={() => rate(false)} aria-pressed={vote === false} aria-label="Not helpful">
            <Icon name="thumbDown" size={15} />
          </button>
          {vote !== null && <span className="vote-thanks">Thanks for the feedback!</span>}
        </span>
      </div>
      {related.length > 0 && (
        <div className="related">
          <span className="related-label">Related questions</span>
          <div className="chips">
            {related.map((q, i) => (
              <button key={q} type="button" className="chip chip-small" style={{ "--i": i }} onClick={() => onAsk(q)} disabled={busy}>
                {q}
              </button>
            ))}
          </div>
        </div>
      )}
    </>
  );
}

function AnswerHeader({ msg }) {
  if (msg.mode === "small_talk") return null;
  if (msg.mode === "not_found") {
    return <p className="answer-meta is-warn"><Icon name="search" size={15} /> Not found in the knowledge base</p>;
  }
  const n = msg.sources.length;
  return (
    <p className="answer-meta">
      <Icon name="check" size={15} strokeWidth={2.6} />
      Answered from {n} source{n === 1 ? "" : "s"} in {(msg.latency_ms / 1000).toFixed(1)} s
      {msg.mode === "extractive" && <span className="answer-badge">Passages only</span>}
    </p>
  );
}

export default function ChatView({ meta, health, onOpenDocuments }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [scope, setScope] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);

  useEffect(() => {
    if (messages.length || busy) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);

  async function ask(question) {
    const q = question.trim();
    if (!q || busy) return;
    const history = messages.filter((m) => !m.error).slice(-6).map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { id: nextId++, role: "user", content: q, scope }]);
    setInput("");
    setBusy(true);
    try {
      const res = await api.chat(q, history, scope);
      setMessages((prev) => [...prev, { id: nextId++, role: "assistant", content: res.answer, question: q, animate: true, ...res }]);
    } catch (err) {
      setMessages((prev) => [...prev, { id: nextId++, role: "assistant", error: true, content: err.message, retry: q }]);
    } finally {
      setBusy(false);
    }
  }

  function doneTyping(id) {
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, animate: false } : m)));
  }

  const empty = messages.length === 0;
  const kb = health?.knowledge_base;
  const kbEmpty = health?.ready && kb?.documents === 0;
  const categories = (kb?.by_category || []).map((c) => c.category);

  return (
    <section className="chat" aria-label="Conversation">
      <div className="chat-scroll">
        <div className={`chat-column ${empty ? "is-welcome" : ""}`}>
          {empty && !kbEmpty && (
            <Hero kb={kb} institution={health?.institution} selected={scope} onSelect={setScope} onAsk={ask} busy={busy} />
          )}
          {empty && kbEmpty && (
            <div className="empty-kb">
              <h2>No documents yet</h2>
              <p>Add the university's documents first, then come back to ask questions.</p>
              <button className="button button-primary" onClick={onOpenDocuments}>Add documents</button>
            </div>
          )}

          {messages.map((m) => {
            if (m.role === "user") {
              const sm = m.scope ? categoryMeta(m.scope) : null;
              return (
                <div key={m.id} className="msg msg-user">
                  {sm && <span className="msg-scope" style={{ "--c": sm.color }}><Icon name={sm.icon} size={13} />{sm.short}</span>}
                  <p>{m.content}</p>
                </div>
              );
            }
            if (m.error) {
              return (
                <div key={m.id} className="msg msg-error" role="alert">
                  <p>{m.content}</p>
                  <button className="pill-btn" onClick={() => ask(m.retry)} disabled={busy}>
                    <Icon name="refresh" size={15} /> Try again
                  </button>
                </div>
              );
            }
            return (
              <article key={m.id} className={`msg msg-assistant mode-${m.mode}`}>
                <div className="answer-card">
                  <AnswerHeader msg={m} />
                  <AnswerBody text={m.content} msgId={m.id} sources={m.sources} animate={m.animate} onDone={() => doneTyping(m.id)} />
                  {!m.animate && m.sources?.length > 0 && (
                    <>
                      <SourceList sources={m.sources} msgId={m.id} />
                      <HowItWasMade msg={m} health={health} />
                    </>
                  )}
                  {!m.animate && m.mode === "extractive" && m.warning && (
                    <p className="answer-note">
                      {m.warning.startsWith("LLM error")
                        ? "The language model couldn't be reached, so the matching passages are shown instead."
                        : "Connect a language model (LLM_API_KEY in .env) to get written answers instead of passages."}
                    </p>
                  )}
                </div>
                {!m.animate && m.mode !== "small_talk" && <AnswerActions msg={m} onAsk={ask} busy={busy} />}
              </article>
            );
          })}

          {busy && <Pipeline passages={kb?.chunks} llmReady={health?.llm?.ready} />}
          <div ref={endRef} />
        </div>
      </div>

      <Composer
        value={input}
        onChange={setInput}
        onSubmit={ask}
        busy={busy}
        scope={scope}
        onScope={setScope}
        categories={categories.length ? categories : meta.categories}
      />
    </section>
  );
}
