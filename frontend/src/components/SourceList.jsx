import { useEffect, useState } from "react";
import { api, categoryMeta } from "../api.js";
import Icon from "./icons.jsx";

// Chunks may start with "[Section: ...]" (added by Module 2); show it as a sub-heading.
function splitSection(text) {
  const m = /^\[Section: ([^\]]+)\]\n?/.exec(text || "");
  const body = m ? text.slice(m[0].length) : text || "";
  return { section: m ? m[1] : null, body: plain(body) };
}

// Passages keep their markdown markers for the LLM; strip them for display.
function plain(text) {
  return text
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^>\s?/gm, "")
    .replace(/^[-*]\s+/gm, "• ")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/^\|?\s*-{3,}.*$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

// Cosine similarity mapped to a 0-100% bar (0.2 -> empty, 0.8 -> full).
const meterWidth = (score) => Math.round(Math.min(1, Math.max(0.06, (score - 0.2) / 0.6)) * 100);

function SourceCard({ source, msgId, index }) {
  const [open, setOpen] = useState(false);
  const [filled, setFilled] = useState(false);
  const { section, body } = splitSection(source.text);
  const m = categoryMeta(source.category);

  useEffect(() => {
    const t = setTimeout(() => setFilled(true), 120 + index * 120);
    return () => clearTimeout(t);
  }, [index]);

  return (
    <li
      id={`src-${msgId}-${source.ref}`}
      className={`source ${source.cited ? "is-cited" : "is-uncited"}`}
      style={{ "--c": m.color, "--t": m.tint, "--i": index }}
    >
      <div className="source-top">
        <span className="source-ref" aria-label={`Source ${source.ref}`}>{source.ref}</span>
        <span className="source-cat"><Icon name={m.icon} size={14} />{m.short}</span>
        {source.page ? <span className="source-page">Page {source.page}</span> : null}
      </div>
      <p className="source-title">{source.title}</p>
      {section && <p className="source-section">{section}</p>}

      <div className="meter" title="How closely this passage matches your question (cosine similarity)">
        <span className="meter-label">Relevance</span>
        <span className="meter-track">
          <span className="meter-fill" style={{ width: filled ? `${meterWidth(source.score)}%` : "0%" }} />
        </span>
        <span className="meter-value">{source.score.toFixed(2)}</span>
      </div>

      <p className={`source-text ${open ? "" : "is-clamped"}`}>{body}</p>
      <div className="source-actions">
        <button type="button" className="link-button" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? "Show less" : "Read passage"}
        </button>
        <a className="link-button" href={api.fileUrl(source.document_id)} target="_blank" rel="noreferrer">
          Open document <Icon name="external" size={13} />
        </a>
      </div>
    </li>
  );
}

export default function SourceList({ sources, msgId }) {
  const cited = sources.filter((s) => s.cited);
  const others = sources.filter((s) => !s.cited);
  const [showOthers, setShowOthers] = useState(false);
  const primary = cited.length ? cited : others;

  return (
    <div className="sources">
      <h4 className="sources-title">{cited.length ? "Sources used" : "Matching passages"}</h4>
      <ol className="source-grid">
        {primary.map((s, i) => (
          <SourceCard key={s.chunk_id} source={s} msgId={msgId} index={i} />
        ))}
        {showOthers && cited.length > 0 &&
          others.map((s, i) => <SourceCard key={s.chunk_id} source={s} msgId={msgId} index={i} />)}
      </ol>
      {cited.length > 0 && others.length > 0 && (
        <button type="button" className="link-button sources-more" onClick={() => setShowOthers((v) => !v)} aria-expanded={showOthers}>
          {showOthers ? "Hide" : "Show"} {others.length} other retrieved passage{others.length > 1 ? "s" : ""}
        </button>
      )}
    </div>
  );
}
