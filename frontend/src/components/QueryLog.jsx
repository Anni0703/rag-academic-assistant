import { useEffect, useState } from "react";
import { api, formatDate } from "../api.js";
import Icon from "./icons.jsx";

export default function QueryLog({ onAuthError }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [onlyUnanswered, setOnlyUnanswered] = useState(false);

  // Loaded once per mount; the parent remounts this component (via `key`) after changes.
  useEffect(() => {
    api
      .queries()
      .then(setData)
      .catch((err) => {
        onAuthError(err);
        setError(err.message);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (error) return <section className="panel"><p className="form-error">{error}</p></section>;
  if (!data) return null;

  const rows = data.recent.filter((q) => q.mode !== "small_talk" && (!onlyUnanswered || !q.answered));
  const { total, answered, not_found, helpful = 0, not_helpful = 0 } = data.stats;

  return (
    <section className="panel">
      <div className="staff-head">
        <h3 className="panel-title">Questions students asked</h3>
        <label className="check">
          <input type="checkbox" checked={onlyUnanswered} onChange={(e) => setOnlyUnanswered(e.target.checked)} />
          Only show unanswered
        </label>
      </div>
      <p className="panel-text">
        {total === 0
          ? "No questions yet."
          : `${answered} of ${total} questions answered from the documents, ${not_found} not found. Students rated ${helpful} answer${helpful === 1 ? "" : "s"} helpful and ${not_helpful} not helpful. Unanswered questions show which documents are missing.`}
      </p>
      {rows.length > 0 && (
        <ul className="qlog">
          {rows.map((q) => (
            <li key={q.id} className={q.answered ? "" : "is-missing"}>
              <span className="qlog-q">{q.question}</span>
              <span className="qlog-meta">
                {q.feedback === 1 && <Icon name="thumbUp" size={13} className="fb-up" />}
                {q.feedback === 0 && <Icon name="thumbDown" size={13} className="fb-down" />}
                {q.answered ? "Answered" : "Not found"}
                {q.top_score != null ? `, best match ${q.top_score.toFixed(2)}` : ""}, {formatDate(q.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
