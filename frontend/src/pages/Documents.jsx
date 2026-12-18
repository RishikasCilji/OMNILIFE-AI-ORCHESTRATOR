import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { DocumentsAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Loading,
  PageHeader,
  Spinner,
  StatusBadge,
} from "../components/ui.jsx";
import { formatCurrency, formatDateTime, titleCase } from "../lib/format.js";

// Fallback lists, used only until GET /documents/supported-formats answers.
// The backend is the single source of truth for both catalogues.
const FALLBACK_DOC_TYPES = [
  { value: "auto", label: "Detect automatically" },
  "pan", "aadhaar", "passport", "driving_license", "voter_id", "address_proof",
  "bank_statement", "salary_slip", "electricity_bill", "water_bill", "gas_bill",
  "internet_bill", "telephone_bill", "payment_receipt", "rent_receipt", "invoice",
  "emi_statement", "insurance", "insurance_policy", "income_certificate", "other",
].map((t) => (typeof t === "string" ? { value: t, label: titleCase(t) } : t));

const FALLBACK_PURPOSES = [
  { value: "kyc_verification", label: "KYC verification" },
  { value: "financial_reconciliation", label: "Financial reconciliation" },
  { value: "scheme_application", label: "Scheme application / eligibility" },
  { value: "loan_application", label: "Loan application" },
];

// Honest extraction-status → badge tone + label (no mock confidence shown).
const STATUS_LABELS = {
  extracted: { label: "Extracted", tone: "green" },
  partial: { label: "Partial", tone: "amber" },
  needs_manual_review: { label: "Needs manual review", tone: "amber" },
  unsupported: { label: "Unsupported", tone: "red" },
  empty: { label: "Empty", tone: "red" },
  failed: { label: "Extraction failed", tone: "red" },
};

export default function Documents() {
  const docs = useApi(() => DocumentsAPI.list(), []);
  const [formats, setFormats] = useState(null);

  useEffect(() => {
    DocumentsAPI.supportedFormats().then(setFormats).catch(() => setFormats(null));
  }, []);

  return (
    <div>
      <PageHeader
        title="Documents / KYC"
        subtitle="Documents are processed temporarily: real content is extracted, PII is masked, and the raw file is purged. Only masked metadata is stored."
      />

      <div className="mb-6 rounded-lg border border-brand-100 bg-brand-50 p-4 text-sm text-brand-800">
        <strong>Privacy pipeline:</strong> Upload → <em>extract real content</em> →{" "}
        <em>detect &amp; mask PII</em> → <em>purge raw file</em> → store masked metadata only.
        Processing requires your explicit{" "}
        <Link to="/consent" className="font-semibold underline">document-processing consent</Link>.
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Upload onUploaded={docs.reload} formats={formats} />
        <div className="lg:col-span-2">
          <Card title="Your documents">
            {docs.loading && <Loading />}
            {docs.error && <ErrorState message={docs.error} onRetry={docs.reload} />}
            {docs.data && docs.data.length === 0 && (
              <EmptyState title="No documents" hint="Upload a file to see the privacy pipeline in action." icon="📄" />
            )}
            {docs.data && docs.data.length > 0 && (
              <div className="space-y-3">
                {docs.data.map((d) => (
                  <DocRow key={d.id} doc={d} onChange={docs.reload} />
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function Upload({ onUploaded, formats }) {
  const [docType, setDocType] = useState("auto");
  const [purpose, setPurpose] = useState("kyc_verification");
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef();
  const toast = useToast();

  const accept = formats?.extensions?.map((e) => `.${e}`).join(",") || "";
  const maxMb = formats?.max_upload_mb;
  const docTypes = formats?.document_types?.length ? formats.document_types : FALLBACK_DOC_TYPES;
  const purposes = formats?.purposes?.length ? formats.purposes : FALLBACK_PURPOSES;
  const selectedPurpose = purposes.find((p) => p.value === purpose);

  async function submit(e) {
    e.preventDefault();
    if (!file) {
      toast.error("Choose a file first.");
      return;
    }
    // Validate locally so an obviously wrong file never leaves the browser; the
    // backend re-validates extension, content and size regardless.
    const ext = file.name.includes(".") ? file.name.split(".").pop().toLowerCase() : "";
    if (formats?.extensions?.length && !formats.extensions.includes(ext)) {
      toast.error(
        ext
          ? `'.${ext}' files are not supported. Supported: ${formats.extensions.join(", ")}.`
          : `The file has no extension. Supported: ${formats.extensions.join(", ")}.`
      );
      return;
    }
    if (maxMb && file.size === 0) {
      toast.error("The file is empty — there is nothing to extract.");
      return;
    }
    if (maxMb && file.size > maxMb * 1024 * 1024) {
      toast.error(`File exceeds the ${maxMb} MB limit.`);
      return;
    }
    setBusy(true);
    try {
      await DocumentsAPI.upload(file, docType, purpose);
      toast.success("Uploaded. Now process it to extract, mask & purge.");
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      onUploaded();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Upload a document">
      <form onSubmit={submit} className="space-y-4">
        <Field
          label="Document type"
          hint="Leave on auto-detect to classify from the document's content; pick a type to extract against it."
        >
          <select className="input" value={docType} onChange={(e) => setDocType(e.target.value)}>
            {docTypes.map((t) => (
              <option key={t.value} value={t.value}>{t.label || titleCase(t.value)}</option>
            ))}
          </select>
        </Field>
        <Field
          label="Purpose"
          hint={selectedPurpose?.description}
        >
          <select className="input" value={purpose} onChange={(e) => setPurpose(e.target.value)}>
            {purposes.map((p) => (
              <option key={p.value} value={p.value}>{p.label || titleCase(p.value)}</option>
            ))}
          </select>
        </Field>
        <Field
          label="File"
          hint={
            formats
              ? `Supported: ${formats.extensions.join(", ")} · max ${maxMb} MB.`
              : "PDF, images, Office docs, CSV/TXT."
          }
        >
          <input
            ref={inputRef}
            className="input"
            type="file"
            accept={accept}
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
        </Field>
        <button className="btn-primary w-full" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Upload
        </button>
      </form>
    </Card>
  );
}

function DocRow({ doc, onChange }) {
  const [busy, setBusy] = useState(null);
  const [meta, setMeta] = useState(null);
  const toast = useToast();

  async function act(kind, fn, successMsg) {
    setBusy(kind);
    try {
      const res = await fn();
      if (successMsg) toast.success(successMsg);
      if (kind === "process" || kind === "reclassify") setMeta(res.metadata);
      if (kind === "metadata") setMeta(res);
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  const reclassify = (type) =>
    act(
      "reclassify",
      () => DocumentsAPI.reclassify(doc.id, type),
      `Re-extracted as ${titleCase(type)}.`
    );

  return (
    <div className="rounded-lg border border-slate-200 p-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="font-medium text-slate-800">
            {doc.filename}{" "}
            <span className="text-xs text-slate-400">· {titleCase(doc.doc_type)}</span>
            {doc.detected_type && (
              <span className="ml-1 text-xs text-slate-400">
                (detected: {titleCase(doc.detected_type)})
              </span>
            )}
          </div>
          <div className="mt-1 flex items-center gap-2 text-xs text-slate-500">
            <StatusBadge status={doc.status} />
            {doc.raw_purged && <Badge tone="green">Raw purged</Badge>}
            <span>{formatDateTime(doc.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap justify-end gap-1">
          {doc.status === "uploaded" && (
            <button
              className="btn-primary px-2 py-1 text-xs"
              disabled={busy}
              onClick={() => act("process", () => DocumentsAPI.process(doc.id), "Processed: extracted, masked & purged.")}
            >
              {busy === "process" ? "…" : "Process"}
            </button>
          )}
          {doc.status === "processed" && (
            <button
              className="btn-ghost px-2 py-1 text-xs"
              disabled={busy}
              onClick={() => act("confirm", () => DocumentsAPI.confirm(doc.id), "Confirmed.")}
            >
              {busy === "confirm" ? "…" : "Confirm"}
            </button>
          )}
          {doc.status !== "uploaded" && (
            <button
              className="btn-ghost px-2 py-1 text-xs"
              disabled={busy}
              onClick={() => act("metadata", () => DocumentsAPI.metadata(doc.id))}
            >
              {busy === "metadata" ? "…" : "Metadata"}
            </button>
          )}
          <button
            className="btn-danger px-2 py-1 text-xs"
            disabled={busy}
            onClick={() => act("delete", () => DocumentsAPI.remove(doc.id), "Deleted.")}
          >
            {busy === "delete" ? "…" : "Delete"}
          </button>
        </div>
      </div>

      {meta && (
        <MetaView meta={meta} doc={doc} onReclassify={reclassify} />
      )}
      {meta && <ProfileCandidates doc={doc} onApplied={onChange} />}
      {doc.status !== "uploaded" && doc.status !== "deleted" && (
        <ReconcilePanel doc={doc} onChange={onChange} />
      )}
    </div>
  );
}

function MetaView({ meta, doc, onReclassify }) {
  const status = STATUS_LABELS[meta.extraction_status] || null;
  // Only fields the extractor actually returned a value for (already masked server-side).
  const fields = Object.fromEntries(
    Object.entries(meta.extracted_fields || {}).filter(
      ([, v]) => v !== null && v !== undefined && String(v).trim() !== "" && v !== "Not found"
    )
  );
  const hasFields = Object.keys(fields).length > 0;
  const labels = meta.field_labels || {};
  // No text could be read at all (vs. text read but no supported fields in it).
  const unreadable = ["needs_manual_review", "failed", "empty", "unsupported"].includes(
    meta.extraction_status
  );

  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs">
      <div className="mb-1 flex flex-wrap items-center gap-2 font-semibold text-slate-600">
        Document metadata
        {status && <Badge tone={status.tone}>{status.label}</Badge>}
        {meta.detected_type && <Badge tone="blue">{titleCase(meta.detected_type)}</Badge>}
        {meta.document_category && meta.document_category !== meta.detected_type && (
          <Badge>{titleCase(meta.document_category)}</Badge>
        )}
        {meta.ocr_used && <Badge tone="slate">OCR</Badge>}
      </div>
      {/* The processing error is specific to this file (e.g. OCR needed but unavailable). */}
      {meta.error && hasFields && (
        <p className="mb-2 text-amber-700">{meta.error}</p>
      )}

      {/* The content says the user picked the wrong type — offer the correction. */}
      {meta.suggested_type && doc && onReclassify && (
        <p className="mb-2 text-amber-700">
          This looks like a {titleCase(meta.suggested_type)}, not a {titleCase(doc.doc_type)}.{" "}
          <button
            type="button"
            className="font-semibold underline"
            onClick={() => onReclassify(meta.suggested_type)}
          >
            Extract as {titleCase(meta.suggested_type)}
          </button>
        </p>
      )}

      {meta.pii_detected?.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-1">
          {meta.pii_detected.map((t) => (
            <Badge key={t} tone="amber">{t}</Badge>
          ))}
        </div>
      )}
      {hasFields ? (
        <table className="w-full">
          <tbody>
            {Object.entries(fields).map(([k, v]) => (
              <tr key={k}>
                <td className="py-0.5 pr-3 font-medium text-slate-500">{labels[k] || titleCase(k)}</td>
                <td className="py-0.5 font-mono text-slate-700">{v}</td>
                <td className="py-0.5 pl-2 text-right text-[10px] text-slate-400">
                  {meta.field_validation?.[k] && meta.field_validation[k] !== "present"
                    ? meta.field_validation[k]
                    : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : unreadable ? (
        <div className="text-slate-600">
          <p className="font-medium">Text extraction unavailable. Manual review required.</p>
          {meta.error && <p className="mt-1 text-[11px] text-slate-400">{meta.error}</p>}
        </div>
      ) : (
        <p className="text-slate-500">No supported fields were found in this document.</p>
      )}
      {hasFields && meta.missing_fields?.length > 0 && (
        <p className="mt-2 text-slate-400">
          Not found in this document:{" "}
          {meta.missing_fields.map((f) => labels[f] || titleCase(f)).join(", ")}.
        </p>
      )}
    </div>
  );
}

const MODULE_LABEL = { banking: "Banking", lending: "Lending / EMI", insurance: "Insurance" };

// Profile attributes the document evidences. Applying is always explicit —
// a document never overwrites a user-confirmed value on its own.
function ProfileCandidates({ doc, onApplied }) {
  const [candidates, setCandidates] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  useEffect(() => {
    let live = true;
    DocumentsAPI.profileCandidates(doc.id)
      .then((rows) => live && setCandidates(rows))
      .catch(() => live && setCandidates([]));
    return () => {
      live = false;
    };
  }, [doc.id]);

  if (!candidates || candidates.length === 0) return null;

  async function applyAll() {
    setBusy(true);
    try {
      const fields = Object.fromEntries(candidates.map((c) => [c.field, c.value]));
      const res = await DocumentsAPI.applyProfileUpdate(doc.id, fields);
      const applied = Object.keys(res.applied || {});
      if (applied.length) {
        toast.success(`Updated your profile: ${applied.join(", ")}.`);
      }
      const rejected = Object.keys(res.rejected || {});
      if (rejected.length) toast.info(`Not applied: ${rejected.join(", ")}.`);
      onApplied?.();
      setCandidates([]);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-3 rounded-lg border border-dashed border-brand-100 bg-brand-50 p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-brand-800">Profile details this document supports</span>
        <button className="btn-ghost px-2 py-1 text-xs" disabled={busy} onClick={applyAll}>
          {busy ? "…" : "Apply to profile"}
        </button>
      </div>
      <ul className="mt-1 space-y-0.5 text-brand-800">
        {candidates.map((c) => (
          <li key={c.field}>
            <span className="font-medium">{titleCase(c.field)}</span>: {String(c.value)}
            <span className="text-brand-600"> — {c.basis}{c.estimate ? " (estimate)" : ""}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ReconcilePanel({ doc, onChange }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function loadPreview(targetId = null) {
    setBusy(true);
    try {
      const res = await DocumentsAPI.reconcilePreview(doc.id, targetId);
      setPreview(res);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function apply(opts) {
    setBusy(true);
    try {
      const res = await DocumentsAPI.reconcileApply(doc.id, {
        module: preview?.module || null,
        ...opts,
      });
      if (res.status === "applied" || res.status === "linked_existing") {
        toast.success(res.message || "Imported and balance updated.");
      } else if (res.status === "duplicate") {
        toast.error("Still looks like a duplicate.");
      } else {
        toast.info(res.message || "Done.");
      }
      setPreview({ ...preview, _result: res });
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-3 rounded-lg border border-dashed border-slate-200 p-3 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-slate-600">Financial reconciliation</span>
        <button className="btn-ghost px-2 py-1 text-xs" disabled={busy} onClick={() => loadPreview()}>
          {busy ? "…" : preview ? "Re-check" : "Check & import"}
        </button>
      </div>

      {preview && !preview._result && (
        <PreviewBody
          preview={preview}
          busy={busy}
          onApply={apply}
          onSelectTarget={(id) => loadPreview(id)}
        />
      )}
      {preview?._result && <ResultBody result={preview._result} />}
    </div>
  );
}

function PreviewBody({ preview, busy, onApply, onSelectTarget }) {
  const money = (v) => (v == null ? "—" : formatCurrency(v));
  const cand = preview.candidate;

  if (preview.action === "not_payable" || preview.action === "not_permitted" || preview.action === "reference_only") {
    return <p className="mt-2 text-amber-700">{preview.reason}</p>;
  }
  if (preview.action === "no_evidence" || preview.action === "needs_manual_review") {
    return <p className="mt-2 text-slate-500">{preview.reason}</p>;
  }
  if (preview.action === "applied" || preview.action === "linked_existing") {
    return <p className="mt-2 text-emerald-700">{preview.reason || "Already imported — no change made."}</p>;
  }
  if (preview.action === "statement") {
    return (
      <div className="mt-2 space-y-2">
        <p className="text-slate-600">{preview.reason}</p>
        {preview.lines?.length > 0 && (
          <div className="max-h-48 overflow-y-auto rounded bg-slate-50 p-2 font-mono text-[11px]">
            {preview.lines.map((l) => (
              <div key={l.index} className="flex justify-between gap-2">
                <span className="truncate">
                  {l.date || "—"} · {l.direction || "?"} · {l.description || "—"}
                </span>
                <span className="shrink-0">
                  {money(l.amount)} <span className="text-slate-400">[{l.outcome}]</span>
                </span>
              </div>
            ))}
          </div>
        )}
        <button className="btn-primary px-2 py-1 text-xs" disabled={busy} onClick={() => onApply({})}>
          Import {preview.statement?.new ?? 0} new transaction(s)
        </button>
      </div>
    );
  }

  const isDup = preview.action === "duplicate";
  const needsConfirm = preview.action === "needs_confirmation";
  const needsSelection = preview.action === "needs_selection";
  const association = preview.association;

  return (
    <div className="mt-2 space-y-2">
      {cand && (
        <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-slate-600">
          <span>Target: <strong>{MODULE_LABEL[cand.module] || cand.module}</strong></span>
          <span>Amount: <strong>{money(cand.amount)}</strong></span>
          <span>Status: <strong>{titleCase(cand.status || "")}</strong></span>
          <span>Date: <strong>{cand.date || "—"}</strong></span>
          {cand.biller && <span>Biller: <strong>{cand.biller}</strong></span>}
          {cand.category && <span>Category: <strong>{titleCase(cand.category)}</strong></span>}
          {cand.reference_masked && <span>Ref: <strong className="font-mono">{cand.reference_masked}</strong></span>}
        </div>
      )}
      <p className={isDup ? "text-amber-700" : "text-slate-500"}>{preview.reason}</p>

      {needsSelection && association?.options?.length > 0 && (
        <div className="space-y-1">
          <div className="font-medium text-slate-600">Which record does this payment belong to?</div>
          {association.options.map((o) => (
            <button
              key={o.id}
              className="btn-ghost block w-full px-2 py-1 text-left text-xs"
              disabled={busy}
              onClick={() => onSelectTarget(o.id)}
            >
              {o.label}
              {association.suggested_id === o.id && <span className="ml-1 text-brand-600">(suggested)</span>}
            </button>
          ))}
          <button
            className="btn-ghost px-2 py-1 text-xs text-slate-500"
            disabled={busy}
            onClick={() => onSelectTarget(0)}
          >
            Not one of mine
          </button>
        </div>
      )}

      {isDup && preview.matches?.length > 0 && (
        <div className="rounded bg-amber-50 p-2">
          <div className="font-medium text-amber-800">Possible existing match(es):</div>
          {preview.matches.map((m) => (
            <div key={m.transaction_id} className="text-amber-700">
              {m.date} · {money(m.amount)} · {m.category}
              {m.reference_masked ? ` · ${m.reference_masked}` : ""} ({m.match_type})
            </div>
          ))}
        </div>
      )}

      {preview.confirmations?.length > 0 && (
        <ul className="list-disc pl-4 text-amber-700">
          {preview.confirmations.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap gap-2">
        {preview.action === "apply" && (
          <button className="btn-primary px-2 py-1 text-xs" disabled={busy} onClick={() => onApply({})}>
            {busy ? "…" : "Import as new transaction"}
          </button>
        )}
        {needsConfirm && (
          <button className="btn-primary px-2 py-1 text-xs" disabled={busy} onClick={() => onApply({ confirm: true })}>
            {busy ? "…" : "Confirm & import"}
          </button>
        )}
        {preview.action === "possible_duplicate" && (
          <button className="btn-danger px-2 py-1 text-xs" disabled={busy} onClick={() => onApply({ confirm: true })}>
            {busy ? "…" : "It is a different payment — import"}
          </button>
        )}
        {isDup && (
          <button
            className="btn-ghost px-2 py-1 text-xs"
            disabled={busy}
            onClick={() => onApply({ linkExisting: true })}
          >
            {busy ? "…" : "Link to existing transaction"}
          </button>
        )}
      </div>

      {preview.simulation_note && (
        <p className="text-[10px] text-slate-400">{preview.simulation_note}</p>
      )}
    </div>
  );
}

function ResultBody({ result }) {
  const tone = result.status === "applied" ? "text-emerald-700" : "text-slate-600";
  return (
    <div className={`mt-2 ${tone}`}>
      <p>{result.message}</p>
      {result.balance_updated && result.balance != null && (
        <p className="mt-1 text-slate-500">
          New balance: <strong>{formatCurrency(result.balance)}</strong>
        </p>
      )}
    </div>
  );
}
