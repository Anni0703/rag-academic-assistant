import { useRef, useState } from "react";
import { api, formatBytes } from "../api.js";
import Icon from "./icons.jsx";

// Staff can add a document by uploading a file or by pasting a link
// (university website, Google Drive share link, or any web page).
export default function UploadForm({ meta, onUploaded, onAuthError }) {
  const [mode, setMode] = useState("file");
  const [file, setFile] = useState(null);
  const [url, setUrl] = useState("");
  const [category, setCategory] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const fileRef = useRef(null);

  const accept = meta.allowed_extensions.join(",");
  const ready = category && (mode === "file" ? file : url.trim());

  function pick(f) {
    if (!f) return;
    setFile(f);
    setMessage({ type: "", text: "" });
  }

  function reset() {
    setFile(null);
    setUrl("");
    setTitle("");
    setDescription("");
    if (fileRef.current) fileRef.current.value = "";
  }

  async function submit(e) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setMessage({ type: "", text: "" });
    try {
      let doc;
      if (mode === "file") {
        const form = new FormData();
        form.append("file", file);
        form.append("category", category);
        form.append("title", title);
        form.append("description", description);
        doc = await api.upload(form);
      } else {
        doc = await api.importUrl({ url: url.trim(), category, title, description });
      }
      setMessage({
        type: "ok",
        text: `Added "${doc.title}": ${doc.num_chunks} ${doc.num_chunks === 1 ? "passage is" : "passages are"} now searchable.`,
      });
      reset();
      onUploaded();
    } catch (err) {
      onAuthError(err);
      setMessage({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="upload" onSubmit={submit}>
      <div className="upload-source">
        <div className="segmented" role="radiogroup" aria-label="How to add the document">
          <button
            type="button"
            role="radio"
            aria-checked={mode === "file"}
            className={mode === "file" ? "is-active" : ""}
            onClick={() => setMode("file")}
          >
            <Icon name="upload" size={15} /> Upload a file
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={mode === "link"}
            className={mode === "link" ? "is-active" : ""}
            onClick={() => setMode("link")}
          >
            <Icon name="link" size={15} /> Add from a link
          </button>
        </div>

        {mode === "file" ? (
          <label
            className={`dropzone ${dragging ? "is-dragging" : ""} ${file ? "has-file" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pick(e.dataTransfer.files?.[0]);
            }}
          >
            <input
              ref={fileRef}
              type="file"
              accept={accept}
              className="visually-hidden"
              onChange={(e) => pick(e.target.files?.[0])}
            />
            {file ? (
              <>
                <span className="dropzone-file">{file.name}</span>
                <span className="dropzone-hint">{formatBytes(file.size)}. Click to choose a different file.</span>
              </>
            ) : (
              <>
                <span className="dropzone-icon"><Icon name="upload" size={22} /></span>
                <span className="dropzone-main">Drop a file here or click to choose</span>
                <span className="dropzone-hint">
                  PDF, Word (.docx), TXT or Markdown, up to {meta.max_file_mb} MB
                </span>
              </>
            )}
          </label>
        ) : (
          <div className="linkbox">
            <label className="field">
              <span>Link</span>
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://www.dbuu.ac.in/... or a Google Drive link"
                required
              />
            </label>
            <span className="dropzone-hint">
              A PDF/Word file on the university website, a Google Drive file shared as "Anyone with the link",
              or a web page (its text is saved).
            </span>
          </div>
        )}
      </div>

      <div className="upload-fields">
        <label className="field">
          <span>Category</span>
          <select value={category} onChange={(e) => setCategory(e.target.value)} required>
            <option value="" disabled>Choose a category</option>
            {meta.categories.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Title <em>(optional)</em></span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={mode === "file" ? "Defaults to the file name" : "Defaults to the page or file name"}
            maxLength={200}
          />
        </label>
        <label className="field field-wide">
          <span>Description <em>(optional)</em></span>
          <input
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="e.g. Revised calendar issued in October"
            maxLength={500}
          />
        </label>
        <div className="upload-submit">
          <button className="button button-primary" disabled={busy || !ready}>
            {busy ? (mode === "file" ? "Indexing…" : "Downloading and indexing…") : "Add to knowledge base"}
          </button>
          {busy && <span className="form-note">Extracting text, chunking and embedding. This can take a few seconds.</span>}
        </div>
      </div>
      {message.text && (
        <p className={message.type === "error" ? "form-error" : "form-success"} role="status">
          {message.text}
        </p>
      )}
    </form>
  );
}
