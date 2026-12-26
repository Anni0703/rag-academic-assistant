import { useEffect, useState } from "react";
import { api, categoryMeta, formatDateTime } from "../api.js";
import Icon from "./icons.jsx";
import QueryLog from "./QueryLog.jsx";
import StaffAccounts from "./StaffAccounts.jsx";

const PERIODS = [7, 30, 90];

function pct(x) {
  return x == null ? "–" : `${Math.round(x * 100)}%`;
}

function niceMax(n) {
  if (n <= 4) return 4;
  if (n <= 10) return Math.ceil(n / 2) * 2;          // even, so the middle gridline is a whole number
  const step = 10 ** Math.floor(Math.log10(n));
  return Math.ceil(n / step) * step;
}

function seconds(ms) {
  if (ms == null) return "–";
  return ms < 1000 ? `${(ms / 1000).toFixed(2)} s` : `${(ms / 1000).toFixed(1)} s`;
}

function DailyChart({ daily }) {
  const W = 720;
  const H = 210;
  const pad = { l: 34, r: 8, t: 10, b: 26 };
  const max = niceMax(Math.max(...daily.map((d) => d.answered + d.not_found), 0));
  const bw = (W - pad.l - pad.r) / daily.length;
  const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - v / max);
  const every = Math.ceil(daily.length / 10);
  const total = daily.reduce((s, d) => s + d.answered + d.not_found, 0);
  const ticks = [0, max / 2, max];

  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img"
         aria-label={`Questions per day: ${total} in ${daily.length} days`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="chart-grid" />
          <text x={pad.l - 6} y={y(t) + 4} className="chart-axis" textAnchor="end">{t}</text>
        </g>
      ))}
      {daily.map((d, i) => {
        const x = pad.l + i * bw + bw * 0.15;
        const w = bw * 0.7;
        const label = new Date(`${d.date}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
        return (
          <g key={d.date}>
            <title>{`${label}: ${d.answered} answered, ${d.not_found} not found`}</title>
            {d.answered > 0 && (
              <rect x={x} y={y(d.answered)} width={w} height={y(0) - y(d.answered)} rx={Math.min(3, w / 3)} className="bar-answered" />
            )}
            {d.not_found > 0 && (
              <rect x={x} y={y(d.answered + d.not_found)} width={w} height={y(d.answered) - y(d.answered + d.not_found)}
                    rx={Math.min(3, w / 3)} className="bar-missing" />
            )}
            {i % every === 0 && (
              <text x={x + w / 2} y={H - 8} className="chart-axis" textAnchor="middle">{label}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

function HBars({ items, label, color }) {
  const max = Math.max(...items.map((i) => i.count), 1);
  return (
    <ul className="hbars">
      {items.map((it) => (
        <li key={it[label]}>
          <span className="hbar-label">{it[label]}</span>
          <span className="hbar-track">
            <span className="hbar-fill" style={{ width: `${(it.count / max) * 100}%`, background: color(it) }} />
          </span>
          <span className="hbar-value">{it.count}</span>
        </li>
      ))}
    </ul>
  );
}

function Hours({ hours }) {
  const max = Math.max(...hours, 1);
  const busiest = hours.indexOf(Math.max(...hours));
  return (
    <>
      <div className="hours" role="img" aria-label={`Busiest hour: ${busiest}:00 to ${busiest + 1}:00`}>
        {hours.map((n, h) => (
          <span key={h} className="hour" title={`${h}:00–${h + 1}:00: ${n} question${n === 1 ? "" : "s"}`}>
            <span className="hour-bar" style={{ height: `${(n / max) * 100}%` }} />
          </span>
        ))}
      </div>
      <div className="hours-axis" aria-hidden="true"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
    </>
  );
}

export default function DashboardView({ staff, onAuthError }) {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setError("");
    api
      .analytics(days)
      .then((d) => !cancelled && setData(d))
      .catch((err) => {
        onAuthError(err);
        if (!cancelled) setError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [days, onAuthError]);

  const t = data?.totals;

  return (
    <div className="docs-page dash-page">
      <section className="docs-intro">
        <div>
          <h2 className="page-title">Dashboard</h2>
          <p className="page-text">
            {data
              ? `What students asked in the last ${data.days} days. ${data.all_time_questions} questions since the assistant started.`
              : "Loading…"}
          </p>
        </div>
        <div className="seg" role="group" aria-label="Period">
          {PERIODS.map((p) => (
            <button key={p} className={days === p ? "is-active" : ""} aria-pressed={days === p} onClick={() => setDays(p)}>
              {p} days
            </button>
          ))}
        </div>
      </section>

      {error && <p className="form-error">{error}</p>}

      {t && (
        <>
          <section className="kpis" aria-label="Summary">
            <div className="kpi">
              <span className="kpi-value">{t.questions}</span>
              <span className="kpi-label">questions asked</span>
            </div>
            <div className="kpi">
              <span className="kpi-value">{pct(t.answer_rate)}</span>
              <span className="kpi-label">answered from the documents ({t.answered})</span>
            </div>
            <div className="kpi kpi-warn">
              <span className="kpi-value">{t.not_found}</span>
              <span className="kpi-label">not found in the documents</span>
            </div>
            <div className="kpi">
              <span className="kpi-value kpi-split">
                <Icon name="thumbUp" size={18} /> {t.helpful}
                <Icon name="thumbDown" size={18} /> {t.not_helpful}
              </span>
              <span className="kpi-label">student ratings</span>
            </div>
            <div className="kpi">
              <span className="kpi-value">{seconds(t.median_latency_ms)}</span>
              <span className="kpi-label">typical answer time</span>
            </div>
          </section>

          <section className="panel">
            <div className="staff-head">
              <h3 className="panel-title">Questions per day</h3>
              <span className="legend">
                <span><i className="sw sw-answered" /> Answered</span>
                <span><i className="sw sw-missing" /> Not found</span>
              </span>
            </div>
            {t.questions === 0 ? (
              <p className="panel-text">No questions in this period yet.</p>
            ) : (
              <DailyChart daily={data.daily} />
            )}
          </section>

          <div className="dash-grid">
            <section className="panel">
              <h3 className="panel-title">Topics students ask about</h3>
              <p className="panel-text">Category of the document each answer came from.</p>
              {data.topics.length ? (
                <HBars items={data.topics} label="category" color={(it) => categoryMeta(it.category).color} />
              ) : (
                <p className="panel-text">No answered questions yet.</p>
              )}
            </section>
            <section className="panel">
              <h3 className="panel-title">Most used documents</h3>
              <p className="panel-text">Documents that answered the most questions.</p>
              {data.top_documents.length ? (
                <HBars items={data.top_documents} label="title" color={() => "var(--blue)"} />
              ) : (
                <p className="panel-text">No answered questions yet.</p>
              )}
            </section>
          </div>

          <div className="dash-grid">
            <section className="panel">
              <h3 className="panel-title">Questions the documents couldn't answer</h3>
              <p className="panel-text">Adding a document that covers these is the quickest way to improve the assistant.</p>
              {data.unanswered.length ? (
                <ul className="qlog dash-list">
                  {data.unanswered.map((u) => (
                    <li key={u.question} className="is-missing">
                      <span className="qlog-q">{u.question}</span>
                      <span className="qlog-meta">
                        {u.count > 1 ? `asked ${u.count} times, last ` : ""}{formatDateTime(u.last_asked)}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="panel-text">Every question in this period was answered.</p>
              )}
            </section>
            <section className="panel">
              <h3 className="panel-title">Answers rated not helpful</h3>
              <p className="panel-text">Check these answers and the documents they came from.</p>
              {data.not_helpful.length ? (
                <ul className="qlog dash-list">
                  {data.not_helpful.map((n) => (
                    <li key={`${n.question}-${n.created_at}`}>
                      <span className="qlog-q">{n.question}</span>
                      <span className="qlog-meta">
                        <Icon name="thumbDown" size={13} className="fb-down" />
                        {n.document ? `from ${n.document}, ` : ""}{formatDateTime(n.created_at)}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="panel-text">No answers were rated not helpful in this period.</p>
              )}
            </section>
          </div>

          <section className="panel">
            <h3 className="panel-title">When students ask</h3>
            <p className="panel-text">Questions by hour of the day (your local time).</p>
            <Hours hours={data.hours} />
          </section>
        </>
      )}

      <QueryLog onAuthError={onAuthError} />

      {staff?.role === "admin" && <StaffAccounts me={staff} onAuthError={onAuthError} />}
    </div>
  );
}
