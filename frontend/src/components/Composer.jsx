import { useEffect, useRef, useState } from "react";
import { STARTER_QUESTIONS, categoryMeta } from "../api.js";
import Icon from "./icons.jsx";

const SpeechRecognition =
  typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

export default function Composer({ value, onChange, onSubmit, busy, scope, onScope, categories }) {
  const inputRef = useRef(null);
  const recRef = useRef(null);
  const menuRef = useRef(null);
  const [listening, setListening] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hint, setHint] = useState(0);

  // Rotate example questions in the placeholder.
  useEffect(() => {
    const t = setInterval(() => setHint((h) => (h + 1) % STARTER_QUESTIONS.length), 3500);
    return () => clearInterval(t);
  }, []);

  // Auto-grow the textarea.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 150)}px`;
  }, [value]);

  // Press "/" anywhere to jump to the question box.
  useEffect(() => {
    function onKey(e) {
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
      if (e.key === "/" && !typing) {
        e.preventDefault();
        inputRef.current?.focus();
      }
      if (e.key === "Escape") setMenuOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (e) => menuRef.current && !menuRef.current.contains(e.target) && setMenuOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuOpen]);

  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);

  function toggleVoice() {
    if (!SpeechRecognition) return;
    if (listening) {
      recRef.current?.stop();
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (e) => onChange([...e.results].map((r) => r[0].transcript).join(" "));
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  }

  function submit(e) {
    e?.preventDefault();
    if (listening) recRef.current?.stop();
    onSubmit(value);
  }

  const m = scope ? categoryMeta(scope) : null;

  return (
    <form className="composer" onSubmit={submit}>
      <div className="composer-inner">
        <div className={`composer-box ${listening ? "is-listening" : ""}`}>
          <div className="scope" ref={menuRef}>
            <button
              type="button"
              className={`scope-btn ${m ? "has-scope" : ""}`}
              style={m ? { "--c": m.color, "--t": m.tint } : undefined}
              onClick={() => setMenuOpen((o) => !o)}
              aria-haspopup="listbox"
              aria-expanded={menuOpen}
              title="Choose which documents to search"
            >
              <Icon name={m ? m.icon : "layers"} size={16} />
              <span>{m ? m.short : "All topics"}</span>
            </button>
            {m && (
              <button type="button" className="scope-clear" onClick={() => onScope("")} aria-label="Search all topics">
                <Icon name="x" size={14} />
              </button>
            )}
            {menuOpen && (
              <ul className="scope-menu" role="listbox" aria-label="Search in">
                <li>
                  <button type="button" role="option" aria-selected={!scope} onClick={() => { onScope(""); setMenuOpen(false); }}>
                    <span className="scope-swatch" style={{ "--c": "#16213E" }}><Icon name="layers" size={14} /></span>
                    All topics
                  </button>
                </li>
                {categories.map((c) => {
                  const cm = categoryMeta(c);
                  return (
                    <li key={c}>
                      <button type="button" role="option" aria-selected={scope === c} onClick={() => { onScope(c); setMenuOpen(false); }}>
                        <span className="scope-swatch" style={{ "--c": cm.color }}><Icon name={cm.icon} size={14} /></span>
                        {c}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <label htmlFor="question" className="visually-hidden">Your question</label>
          <textarea
            id="question"
            ref={inputRef}
            rows={1}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) submit(e);
            }}
            placeholder={listening ? "Listening… speak your question" : `Try: ${STARTER_QUESTIONS[hint]}`}
            maxLength={1000}
            disabled={busy}
          />

          {SpeechRecognition && (
            <button
              type="button"
              className={`icon-btn mic ${listening ? "is-on" : ""}`}
              onClick={toggleVoice}
              disabled={busy}
              aria-pressed={listening}
              aria-label={listening ? "Stop voice input" : "Ask with your voice"}
              title={listening ? "Stop listening" : "Ask with your voice"}
            >
              <Icon name="mic" size={20} />
            </button>
          )}
          <button type="submit" className="send-btn" disabled={busy || !value.trim()} aria-label="Ask">
            <Icon name="send" size={20} strokeWidth={2.4} />
          </button>
        </div>
        <p className="composer-hint">
          Press <kbd>/</kbd> to type, <kbd>Enter</kbd> to ask. Answers come from uploaded documents; for official
          decisions, contact your department.
        </p>
      </div>
    </form>
  );
}
