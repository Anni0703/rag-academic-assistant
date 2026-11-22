import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Turn "[1]" citations into links the markdown renderer hands to our <Cite> button.
function linkCitations(text) {
  return (text || "").replace(/\[(\d{1,2})\](?!\()/g, "[$1](#cite-$1)");
}

const reduceMotion =
  typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

export function focusSource(msgId, ref) {
  const el = document.getElementById(`src-${msgId}-${ref}`);
  if (!el) return;
  el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
  el.classList.remove("is-flashing");
  void el.offsetWidth; // restart the animation
  el.classList.add("is-flashing");
}

// Reveals the answer a few words at a time (like streaming), then renders it fully.
function useTypewriter(text, enabled, onDone) {
  const tokens = (text || "").split(/(\s+)/);
  const [count, setCount] = useState(enabled && !reduceMotion ? 0 : tokens.length);

  useEffect(() => {
    if (!enabled || reduceMotion) {
      onDone?.();
      return;
    }
    let n = 0;
    const step = Math.max(2, Math.ceil(tokens.length / 120)); // ~2 s for long answers
    const t = setInterval(() => {
      n += step;
      setCount(n);
      if (n >= tokens.length) {
        clearInterval(t);
        onDone?.();
      }
    }, 18);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, enabled]);

  return count >= tokens.length ? text : tokens.slice(0, count).join("");
}

export default function AnswerBody({ text, msgId, sources = [], animate = false, onDone }) {
  const shown = useTypewriter(text, animate, onDone);
  const typing = shown.length < (text || "").length;
  const byRef = Object.fromEntries(sources.map((s) => [String(s.ref), s]));

  const components = {
    a({ href = "", children }) {
      if (href.startsWith("#cite-")) {
        const ref = href.slice(6);
        const src = byRef[ref];
        if (!src) return <span className="cite cite-missing">{ref}</span>;
        const label = `${src.title}${src.page ? `, page ${src.page}` : ""}`;
        return (
          <button
            type="button"
            className="cite"
            title={label}
            aria-label={`Source ${ref}: ${label}`}
            onClick={() => focusSource(msgId, ref)}
          >
            {ref}
          </button>
        );
      }
      return (
        <a href={href} target="_blank" rel="noreferrer">
          {children}
        </a>
      );
    },
  };

  return (
    <div className={`answer prose ${typing ? "is-typing" : ""}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {linkCitations(shown)}
      </ReactMarkdown>
    </div>
  );
}
