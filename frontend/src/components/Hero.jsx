import { CATEGORY_META, STARTER_QUESTIONS, categoryMeta } from "../api.js";
import Icon from "./icons.jsx";

// Layered Himalayan ridges at sunrise: the one illustrative moment of the UI.
function Mountains() {
  const pines = [70, 96, 122, 410, 436, 742, 768, 794, 1060, 1086, 1112];
  return (
    <svg className="mountains" viewBox="0 0 1200 260" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <defs>
        <radialGradient id="glow">
          <stop offset="0" stopColor="#FFD166" stopOpacity="0.9" />
          <stop offset="1" stopColor="#FFD166" stopOpacity="0" />
        </radialGradient>
      </defs>
      <g className="sun">
        <circle cx="880" cy="150" r="110" fill="url(#glow)" />
        <circle cx="880" cy="150" r="42" fill="#FFB703" />
      </g>
      <g className="ridge ridge-back">
        <path d="M0 190 L90 150 L150 165 L230 105 L290 140 L360 85 L430 135 L520 95 L600 140 L690 70 L760 120 L840 92 L920 140 L1010 100 L1090 145 L1200 115 L1200 260 L0 260Z" fill="#A9B6EE" />
        <path d="M212 118 L230 105 L250 120 L238 116 L230 123 L221 115Z M340 100 L360 85 L383 103 L370 98 L360 106 L350 97Z M668 88 L690 70 L714 90 L700 85 L690 94 L679 84Z M990 115 L1010 100 L1031 117 L1019 112 L1010 119 L1000 111Z" fill="#FFFFFF" />
      </g>
      <path className="ridge ridge-mid" d="M0 215 L120 172 L200 196 L300 152 L400 190 L480 162 L580 200 L700 150 L800 190 L900 166 L1000 200 L1100 172 L1200 196 L1200 260 L0 260Z" fill="#4C63D2" />
      <g className="ridge ridge-front">
        <path d="M0 238 Q150 206 300 228 T600 224 T900 221 T1200 229 L1200 260 L0 260Z" fill="#12805A" />
        {pines.map((x, i) => (
          <path key={x} d={`M${x} ${200 + (i % 3) * 5} l-10 ${24} h20z`} fill="#0B5E41" />
        ))}
      </g>
    </svg>
  );
}

export default function Hero({ kb, institution, selected, onSelect, onAsk, busy }) {
  const counts = Object.fromEntries((kb?.by_category || []).map((c) => [c.category, c.count]));
  const tiles = Object.keys(CATEGORY_META).filter((c) => counts[c]);
  const questions = selected ? categoryMeta(selected).questions : STARTER_QUESTIONS;

  return (
    <div className="hero">
      <section className="hero-banner">
        <Mountains />
        <div className="hero-copy">
          <p className="hero-hello" lang="hi">नमस्ते!</p>
          <h2 className="hero-title">Ask me anything about academics at {institution || "your university"}.</h2>
          <p className="hero-sub">
            Answers come straight from official university documents, and every answer shows its sources.
          </p>
          {kb && kb.documents > 0 && (
            <ul className="hero-stats" aria-label="Knowledge base">
              <li><strong>{kb.documents}</strong> official documents</li>
              <li><strong>{kb.chunks}</strong> searchable passages</li>
              <li><strong>{tiles.length}</strong> topics</li>
            </ul>
          )}
        </div>
      </section>

      {tiles.length > 0 && (
        <section className="topics" aria-label="Browse by topic">
          <h3 className="section-title">Explore by topic</h3>
          <ul className="tiles">
            {tiles.map((c, i) => {
              const m = categoryMeta(c);
              const active = selected === c;
              return (
                <li key={c} style={{ "--c": m.color, "--t": m.tint, "--i": i }}>
                  <button
                    type="button"
                    className={`tile ${active ? "is-active" : ""}`}
                    aria-pressed={active}
                    onClick={() => onSelect(active ? "" : c)}
                  >
                    <span className="tile-icon"><Icon name={m.icon} size={22} /></span>
                    <span className="tile-name">{m.short}</span>
                    <span className="tile-blurb">{m.blurb}</span>
                    <span className="tile-count">{counts[c]} doc{counts[c] > 1 ? "s" : ""}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {questions.length > 0 && (
        <section className="try" aria-label="Suggested questions">
          <h3 className="section-title">
            {selected ? `Popular ${categoryMeta(selected).short.toLowerCase()} questions` : "Try asking"}
          </h3>
          <div className="chips" key={selected || "all"}>
            {questions.map((q, i) => (
              <button
                key={q}
                type="button"
                className="chip"
                style={{ "--i": i, "--c": selected ? categoryMeta(selected).color : undefined }}
                onClick={() => onAsk(q)}
                disabled={busy}
              >
                {q}
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
