import { api } from "./client.js";

// Thin wrappers around every backend route the UI uses. Grouped by domain so
// pages import a single named object and never hand-write URLs.

export const AuthAPI = {
  register: (data) => api.post("/auth/register", data).then((r) => r.data),
  login: (data) => api.post("/auth/login", data).then((r) => r.data),
  me: () => api.get("/auth/me").then((r) => r.data),
};

export const ProfileAPI = {
  get: () => api.get("/profile").then((r) => r.data),
  update: (data) => api.put("/profile", data).then((r) => r.data),
  getFinancial: () => api.get("/profile/financial").then((r) => r.data),
  updateFinancial: (data) => api.put("/profile/financial", data).then((r) => r.data),
  // Right to erasure (spec §13): permanently delete the account and all its data.
  eraseAccount: () => api.delete("/profile").then((r) => r.data),
};

export const ConsentAPI = {
  purposes: () => api.get("/consent/purposes").then((r) => r.data.purposes),
  list: () => api.get("/consent").then((r) => r.data),
  set: (purpose, granted) =>
    api.post("/consent", { purpose, granted }).then((r) => r.data),
};

export const BankingAPI = {
  summary: () => api.get("/banking/summary").then((r) => r.data),
  transactions: (limit = 50) =>
    api.get("/banking/transactions", { params: { limit } }).then((r) => r.data),
  cashflow: (months = 6) =>
    api.get("/banking/cashflow", { params: { months } }).then((r) => r.data),
  analyze: () => api.get("/banking/analyze").then((r) => r.data),
};

export const LoansAPI = {
  list: () => api.get("/loans").then((r) => r.data),
  create: (data) => api.post("/loans", data).then((r) => r.data),
  emiCalculator: (data) => api.post("/loans/emi-calculator", data).then((r) => r.data),
  analyze: () => api.get("/loans/analyze").then((r) => r.data),
  analysis: (id) => api.get(`/loans/${id}/analysis`).then((r) => r.data),
};

export const InvestmentAPI = {
  getProfile: () => api.get("/investment/profile").then((r) => r.data),
  updateProfile: (data) => api.put("/investment/profile", data).then((r) => r.data),
  quotes: () => api.get("/investment/quotes").then((r) => r.data),
  portfolio: () => api.get("/investment/portfolio").then((r) => r.data),
  trade: (data) => api.post("/investment/trade", data).then((r) => r.data),
  trades: (limit = 50) =>
    api.get("/investment/trades", { params: { limit } }).then((r) => r.data),
  sipCalculator: (data) => api.post("/investment/sip-calculator", data).then((r) => r.data),
  analyze: () => api.get("/investment/analyze").then((r) => r.data),
};

export const InsuranceAPI = {
  list: () => api.get("/insurance").then((r) => r.data),
  create: (data) => api.post("/insurance", data).then((r) => r.data),
  remove: (id) => api.delete(`/insurance/${id}`).then((r) => r.data),
  analyze: () => api.get("/insurance/analyze").then((r) => r.data),
};

export const SchemesAPI = {
  list: (params = {}) => api.get("/schemes", { params }).then((r) => r.data),
  filters: () => api.get("/schemes/filters").then((r) => r.data),
  search: (query, top_k = 8) =>
    api.post("/schemes/search", { query, top_k }).then((r) => r.data),
  match: () => api.get("/schemes/match").then((r) => r.data),
  recommendations: () => api.get("/schemes/recommendations").then((r) => r.data),
  eligibility: () => api.get("/schemes/eligibility").then((r) => r.data),
  coverage: () => api.get("/schemes/coverage").then((r) => r.data),
  get: (code) => api.get(`/schemes/${code}`).then((r) => r.data),
};

export const DocumentsAPI = {
  list: () => api.get("/documents").then((r) => r.data),
  supportedFormats: () => api.get("/documents/supported-formats").then((r) => r.data),
  upload: (file, docType, purpose) => {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    form.append("purpose", purpose);
    return api
      .post("/documents/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
      })
      .then((r) => r.data);
  },
  process: (id) => api.post(`/documents/${id}/process`).then((r) => r.data),
  reclassify: (id, docType) =>
    api.post(`/documents/${id}/reclassify`, { doc_type: docType }).then((r) => r.data),
  confirm: (id) => api.post(`/documents/${id}/confirm`).then((r) => r.data),
  metadata: (id) => api.get(`/documents/${id}/metadata`).then((r) => r.data),
  reconcilePreview: (id, targetId = null) =>
    api
      .get(`/documents/${id}/reconcile/preview`, {
        params: targetId != null ? { target_id: targetId } : undefined,
      })
      .then((r) => r.data),
  reconcileApply: (id, { module = null, confirm = false, targetId = null, linkExisting = false } = {}) =>
    api
      .post(`/documents/${id}/reconcile/apply`, {
        module,
        confirm,
        target_id: targetId,
        link_existing: linkExisting,
      })
      .then((r) => r.data),
  imports: (id) => api.get(`/documents/${id}/imports`).then((r) => r.data),
  profileCandidates: (id) =>
    api.get(`/documents/${id}/profile-candidates`).then((r) => r.data),
  applyProfileUpdate: (id, fields) =>
    api.post(`/documents/${id}/profile-update`, { document_id: id, fields }).then((r) => r.data),
  remove: (id) => api.delete(`/documents/${id}`).then((r) => r.data),
};

export const RecommendationsAPI = {
  list: (includeAll = false) =>
    api.get("/recommendations", { params: { include_all: includeAll } }).then((r) => r.data),
  pendingReview: () => api.get("/recommendations/pending-review").then((r) => r.data),
  review: (id, action, note) =>
    api.post(`/recommendations/${id}/review`, { action, note }).then((r) => r.data),
};

export const NotificationsAPI = {
  list: (includeDismissed = false) =>
    api
      .get("/notifications", { params: { include_dismissed: includeDismissed } })
      .then((r) => r.data),
  read: (id) => api.post(`/notifications/${id}/read`).then((r) => r.data),
  dismiss: (id) => api.post(`/notifications/${id}/dismiss`).then((r) => r.data),
  readAll: () => api.post("/notifications/read-all").then((r) => r.data),
};

export const AuditAPI = {
  agentRuns: (limit = 50) =>
    api.get("/audit/agent-runs", { params: { limit } }).then((r) => r.data),
  logs: (limit = 50) => api.get("/audit/logs", { params: { limit } }).then((r) => r.data),
};

export const DashboardAPI = {
  get: () => api.get("/dashboard").then((r) => r.data),
};

export const OrchestratorAPI = {
  run: (query) => api.post("/orchestrate", { query }).then((r) => r.data),
};

export const MetaAPI = {
  disclaimer: () => api.get("/disclaimer").then((r) => r.data),
};
