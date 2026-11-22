import { useEffect, useState } from "react";
import Icon from "./icons.jsx";

// Live view of the RAG pipeline while the backend works (Modules 4 -> 3 -> 4 -> 5).
export default function Pipeline({ passages, llmReady }) {
  const [step, setStep] = useState(0);

  useEffect(() => {
    const timers = [350, 950, 1600].map((ms, i) => setTimeout(() => setStep(i + 1), ms));
    return () => timers.forEach(clearTimeout);
  }, []);

  const steps = [
    { icon: "brain", label: "Understanding your question" },
    { icon: "search", label: passages ? `Searching ${passages} passages` : "Searching the documents" },
    { icon: "layers", label: "Picking the best sources" },
    { icon: "pen", label: llmReady ? "Writing a grounded answer" : "Collecting the passages" },
  ];

  return (
    <div className="pipeline" role="status" aria-live="polite">
      <ol className="pipeline-steps">
        {steps.map((s, i) => (
          <li key={s.label} className={i < step ? "is-done" : i === step ? "is-active" : ""}>
            <span className="pipeline-dot">
              <Icon name={i < step ? "check" : s.icon} size={16} strokeWidth={2.2} />
            </span>
            <span className="pipeline-label">{s.label}</span>
          </li>
        ))}
      </ol>
      <span className="visually-hidden">{steps[step].label}</span>
    </div>
  );
}
