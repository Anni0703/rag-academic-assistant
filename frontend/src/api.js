// Small wrapper around the FastAPI backend (see app/main.py for the endpoints).

// Staff session: { token, expires_at, user } from POST /api/auth/login.
// Kept in sessionStorage, so it ends when the browser tab is closed.
const SESSION_KEY = "aqa-staff-session";

export const session = {
  get() {
    try {
      return JSON.parse(sessionStorage.getItem(SESSION_KEY)) || null;
    } catch {
      return null;
    }
  },
  set(value) {
    try {
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(value));
    } catch {
      /* storage unavailable: the session lasts until the page reloads */
    }
  },
  clear() {
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      /* ignore */
    }
  },
};

async function request(path, { method = "GET", body, admin = false, form = false } = {}) {
  const headers = {};
  if (admin) headers.Authorization = `Bearer ${session.get()?.token || ""}`;
  if (body && !form) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(path, { method, headers, body: form ? body : body && JSON.stringify(body) });
  } catch {
    throw new Error("Can't reach the server. Check that `python run.py` is still running.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(", ") : data.detail;
    const err = new Error(detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  health: () => request("/api/health"),
  meta: () => request("/api/meta"),
  chat: (question, history, category) =>
    request("/api/chat", { method: "POST", body: { question, history, category: category || null } }),
  feedback: (queryId, helpful) => request("/api/feedback", { method: "POST", body: { query_id: queryId, helpful } }),

  documents: () => request("/api/documents"),
  fileUrl: (id) => `/api/documents/${id}/file`,
  upload: (formData) => request("/api/documents", { method: "POST", body: formData, admin: true, form: true }),
  update: (id, formData) =>
    request(`/api/documents/${id}`, { method: "PATCH", body: formData, admin: true, form: true }),
  remove: (id) => request(`/api/documents/${id}`, { method: "DELETE", admin: true }),

  login: (username, password) => request("/api/auth/login", { method: "POST", body: { username, password } }),
  logout: () => request("/api/auth/logout", { method: "POST", admin: true }),
  me: () => request("/api/auth/me", { admin: true }),
  changePassword: (current_password, new_password) =>
    request("/api/auth/change-password", { method: "POST", body: { current_password, new_password }, admin: true }),
  staffList: () => request("/api/admin/staff", { admin: true }),
  staffCreate: (body) => request("/api/admin/staff", { method: "POST", body, admin: true }),
  staffUpdate: (id, body) => request(`/api/admin/staff/${id}`, { method: "PATCH", body, admin: true }),
  staffDelete: (id) => request(`/api/admin/staff/${id}`, { method: "DELETE", admin: true }),
  analytics: (days) =>
    request(`/api/admin/analytics?days=${days}&tz=${-new Date().getTimezoneOffset()}`, { admin: true }),
  importFolder: () => request("/api/admin/import-folder", { method: "POST", admin: true }),
  importUrl: (body) => request("/api/admin/import-url", { method: "POST", body, admin: true }),
  reindex: () => request("/api/admin/reindex", { method: "POST", admin: true }),
  queries: () => request("/api/admin/queries", { admin: true }),
};

// Every category has a colour, an icon and starter questions (edit freely).
// Colours: Himalayan blue, Buransh (rhododendron) red, marigold, deodar green...
export const CATEGORY_META = {
  Syllabus: {
    color: "#2563EB", tint: "#E6EEFF", icon: "book", short: "Syllabus",
    blurb: "Courses, credits and electives",
    questions: [
      "What subjects are in semester 5 of B.Tech CSE?",
      "How many total credits does the B.Tech CSE programme have?",
      "Which electives can B.Tech CSE students choose?",
    ],
  },
  "Examination Rules": {
    color: "#E11D48", tint: "#FFE6EC", icon: "clipboard", short: "Exams",
    blurb: "Attendance, grading, re-evaluation",
    questions: [
      "What is the minimum attendance to sit the end semester exam?",
      "How do I convert my CGPA to percentage?",
      "How does re-evaluation of an answer sheet work?",
    ],
  },
  "Academic Calendar": {
    color: "#7C3AED", tint: "#F0E8FF", icon: "calendar", short: "Calendar",
    blurb: "Exam dates, holidays, results",
    questions: [
      "When do the end semester theory exams start?",
      "When will the odd semester result be declared?",
      "When does the even semester 2027 begin?",
    ],
  },
  Notices: {
    color: "#EA580C", tint: "#FFEDE0", icon: "megaphone", short: "Notices",
    blurb: "Latest circulars and date sheets",
    questions: [
      "Till when is the university closed for Diwali?",
      "When is the special supplementary exam in October 2026?",
      "When will answer sheets be disclosed?",
    ],
  },
  "Academic Regulations": {
    color: "#0D9488", tint: "#DDF5F2", icon: "scale", short: "Regulations",
    blurb: "Code of conduct and university rules",
    questions: [
      "Who can condone a shortage of attendance?",
      "What is the fine for paying fees late?",
      "Is the university uniform compulsory?",
    ],
  },
  "Fees & Scholarships": {
    color: "#DB2777", tint: "#FFE4F1", icon: "wallet", short: "Fees",
    blurb: "Scholarships, hostel fees, refunds",
    questions: [
      "What scholarship do Uttarakhand domicile students get?",
      "What is the hostel fee for a 3-seater boys room?",
      "Can I get a refund if I leave the hostel?",
    ],
  },
  "Campus & Student Services": {
    color: "#16A34A", tint: "#E0F6E7", icon: "campus", short: "Campus",
    blurb: "Library, transport, grievances",
    questions: [
      "How long can I keep a library book?",
      "How do I file a grievance at DBUU?",
      "What attendance do I need for placement drives?",
    ],
  },
  "Course Material": {
    color: "#CA8A04", tint: "#FFF4D6", icon: "notebook", short: "Material",
    blurb: "Notes and study material",
    questions: [],
  },
  Other: { color: "#64748B", tint: "#EEF1F5", icon: "sparkle", short: "Other", blurb: "Everything else", questions: [] },
};

export const categoryMeta = (c) => CATEGORY_META[c] || CATEGORY_META.Other;
export const categoryColor = (c) => categoryMeta(c).color;

export const STARTER_QUESTIONS = [
  "When do the end semester theory exams start?",
  "What is the minimum attendance to sit the end semester exam?",
  "How do I convert my CGPA to percentage?",
  "What subjects are in semester 5 of B.Tech CSE?",
  "What scholarship do Uttarakhand domicile students get?",
  "Till when is the university closed for Diwali?",
];

export function formatBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function formatDateTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function formatDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
