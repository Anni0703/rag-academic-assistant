import { useState } from "react";
import { api, categoryMeta, formatBytes, formatDate } from "../api.js";
import Icon from "./icons.jsx";

function EditRow({ doc, meta, onDone, onAuthError }) {
  const [title, setTitle] = useState(doc.title);
  const [category, setCategory] = useState(doc.category);
  const [description, setDescription] = useState(doc.description || "");
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(e) {
    e.preventDefault();
    const form = new FormData();
    form.append("title", title);
    form.append("category", category);
    form.append("description", description);
    if (file) form.append("file", file);
    setBusy(true);
    setError("");
    try {
      await api.update(doc.id, form);
      onDone(true);
    } catch (err) {
      onAuthError(err);
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <tr className="edit-row">
      <td colSpan={6}>
        <form className="edit-form" onSubmit={save}>
          <label className="field">
            <span>Title</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={200} />
          </label>
          <label className="field">
            <span>Category</span>
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              {meta.categories.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>
          <label className="field field-wide">
            <span>Description</span>
            <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
          </label>
          <label className="field field-wide">
            <span>Replace with a newer version <em>(optional)</em></span>
            <input type="file" accept={meta.allowed_extensions.join(",")} onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </label>
          <div className="edit-actions">
            <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button>
            <button type="button" className="link-button" onClick={() => onDone(false)} disabled={busy}>Cancel</button>
            {error && <span className="form-error">{error}</span>}
          </div>
        </form>
      </td>
    </tr>
  );
}

export default function DocumentTable({ docs, meta, isStaff, onChanged, onAuthError }) {
  const [editing, setEditing] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [error, setError] = useState("");

  async function remove(id) {
    setError("");
    try {
      await api.remove(id);
      setConfirmDelete(null);
      onChanged();
    } catch (err) {
      onAuthError(err);
      setError(err.message);
    }
  }

  return (
    <>
      {error && <p className="form-error">{error}</p>}
      <div className="table-wrap">
        <table className="doc-table">
          <thead>
            <tr>
              <th scope="col">Document</th>
              <th scope="col">Category</th>
              <th scope="col">File</th>
              <th scope="col" className="num">Passages</th>
              <th scope="col">Updated</th>
              <th scope="col"><span className="visually-hidden">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {docs.map((d) =>
              editing === d.id ? (
                <EditRow
                  key={d.id}
                  doc={d}
                  meta={meta}
                  onAuthError={onAuthError}
                  onDone={(saved) => {
                    setEditing(null);
                    if (saved) onChanged();
                  }}
                />
              ) : (
                <tr key={d.id}>
                  <td>
                    <a className="doc-title" href={api.fileUrl(d.id)} target="_blank" rel="noreferrer">
                      {d.title}
                    </a>
                    {d.description && <span className="doc-desc">{d.description}</span>}
                    {isStaff && d.added_by && <span className="doc-desc doc-by">Added by {d.added_by}</span>}
                  </td>
                  <td>
                    <span className="cat-tag" style={{ "--c": categoryMeta(d.category).color, "--t": categoryMeta(d.category).tint }}>
                      <Icon name={categoryMeta(d.category).icon} size={13} />
                      {d.category}
                    </span>
                  </td>
                  <td className="doc-file">
                    {d.file_type.toUpperCase()}, {formatBytes(d.size_bytes)}
                    {d.num_pages ? `, ${d.num_pages} pages` : ""}
                  </td>
                  <td className="num">{d.num_chunks}</td>
                  <td className="doc-date">{formatDate(d.updated_at)}</td>
                  <td className="doc-actions">
                    {isStaff &&
                      (confirmDelete === d.id ? (
                        <span className="confirm">
                          Delete?
                          <button className="button button-danger" onClick={() => remove(d.id)}>Delete</button>
                          <button className="link-button" onClick={() => setConfirmDelete(null)}>Cancel</button>
                        </span>
                      ) : (
                        <>
                          <button className="link-button" onClick={() => setEditing(d.id)}>Edit</button>
                          <button className="link-button link-danger" onClick={() => setConfirmDelete(d.id)}>
                            Delete
                          </button>
                        </>
                      ))}
                  </td>
                </tr>
              )
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}
