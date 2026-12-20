import { useEffect, useMemo, useRef, useState } from "react";
import { fetchWithAuth } from "../../utils/api";
import { formatFieldErrors } from "../../utils/formatFieldErrors";
import Loader from "../ui/Loader/Loader";
import Modal from "../ui/Modal/Modal";
import styles from "./NotificationCentre.module.css";

export const PRESETS = [
  {
    id: "resend-tracking-link",
    label: "Resend tracking link",
    subject: "{{ conference_title }} — your submission {{ reference }}",
    body: "Dear {{ name }},\n\nYou can review or edit your submission using your personal tracking link:\n\n{{ tracking_link }}\n\nPlease keep this link private; anyone with it can edit your submission.\n",
  },
  {
    id: "registration-reminder",
    label: "Registration reminder",
    subject: "{{ conference_title }} — registration reminder",
    body: "Dear {{ name }},\n\nThis is a reminder about your registration for {{ conference_title }}. Your participant reference is {{ reference }}.\n\nYou can view your submission using your personal tracking link:\n\n{{ tracking_link }}\n",
  },
];

const BODY_TOKENS = [
  "name",
  "email",
  "affiliation",
  "reference",
  "tracking_link",
  "conference_title",
  "abstract_title",
  "arrival_date",
  "departure_date",
];
const SUBJECT_TOKENS = BODY_TOKENS.filter((token) => token !== "tracking_link");
const STATUS_LABELS = {
  pending: "Pending",
  approved: "Published",
  rejected: "Rejected",
};

async function responseError(response, fallback) {
  try {
    const details = formatFieldErrors(await response.json());
    return details || fallback;
  } catch {
    return fallback;
  }
}

function createBatchId() {
  const cryptoApi = globalThis.crypto;
  if (typeof cryptoApi?.randomUUID === "function") {
    return cryptoApi.randomUUID();
  }

  const bytes = new Uint8Array(16);
  if (typeof cryptoApi?.getRandomValues === "function") {
    cryptoApi.getRandomValues(bytes);
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256);
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function TokenPalette({ field, tokens, onInsert, disabled = false }) {
  return (
    <div className={styles.tokenPalette}>
      {tokens.map((token) => (
        <button
          key={token}
          type="button"
          className={styles.tokenButton}
          aria-label={`Insert ${token} into ${field}`}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => onInsert(field, token)}
          disabled={disabled}
        >
          {`{{ ${token} }}`}
        </button>
      ))}
    </div>
  );
}

export default function NotificationComposer({
  focusSubmissionId = null,
  onShowHistory,
}) {
  const [submissions, setSubmissions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [deepLinkError, setDeepLinkError] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [preset, setPreset] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [preview, setPreview] = useState(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [successResult, setSuccessResult] = useState(null);

  const subjectRef = useRef(null);
  const bodyRef = useRef(null);
  const selectAllRef = useRef(null);
  const batchIdRef = useRef(null);
  const sendingRef = useRef(false);
  const appliedDeepLinkRef = useRef(null);
  const previewRequestRef = useRef(0);

  useEffect(() => {
    let active = true;

    async function loadSubmissions() {
      setLoading(true);
      setLoadError("");
      try {
        const responses = await Promise.all(
          ["pending", "approved", "rejected"].map((status) =>
            fetchWithAuth(`/api/admin/submissions/?status=${status}`)
          )
        );
        for (const response of responses) {
          if (!response.ok) {
            throw new Error(
              await responseError(response, "Failed to load submissions.")
            );
          }
        }
        const lists = await Promise.all(
          responses.map((response) => response.json())
        );
        if (!active) return;

        const byId = new Map();
        for (const submission of lists.flat()) {
          if (byId.has(submission.id)) continue;
          byId.set(submission.id, {
            id: submission.id,
            name: submission.name || "",
            email: submission.email || "",
            reference:
              submission.participant_reference || submission.reference || "",
            status: submission.status,
            abstract_title: submission.abstract_title || "",
          });
        }
        setSubmissions(Array.from(byId.values()));
      } catch (error) {
        if (active)
          setLoadError(error.message || "Failed to load submissions.");
      } finally {
        if (active) setLoading(false);
      }
    }

    loadSubmissions();
    return () => {
      active = false;
      previewRequestRef.current += 1;
    };
  }, []);

  function invalidatePayload() {
    batchIdRef.current = null;
    previewRequestRef.current += 1;
    setPreview(null);
    setPreviewError("");
    setPreviewLoading(false);
    setSendError("");
  }

  useEffect(() => {
    if (loading || loadError) return;
    if (focusSubmissionId === null) {
      appliedDeepLinkRef.current = null;
      setDeepLinkError("");
      return;
    }
    if (appliedDeepLinkRef.current === focusSubmissionId) return;
    appliedDeepLinkRef.current = focusSubmissionId;

    const linkedSubmission = submissions.find(
      (submission) => String(submission.id) === String(focusSubmissionId)
    );
    if (!linkedSubmission) {
      setDeepLinkError(
        `Submission ${focusSubmissionId} was not found in this conference.`
      );
      return;
    }
    if (!linkedSubmission.email.trim()) {
      setDeepLinkError(
        `Submission ${focusSubmissionId} has no email address and cannot be selected.`
      );
      return;
    }

    setDeepLinkError("");
    setSearch("");
    setStatusFilter("");
    setSelectedIds((previous) => new Set(previous).add(linkedSubmission.id));
    invalidatePayload();
  }, [focusSubmissionId, loading, loadError, submissions]);

  const filteredSubmissions = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return submissions.filter((submission) => {
      if (statusFilter && submission.status !== statusFilter) return false;
      if (!query) return true;
      return [submission.name, submission.email, submission.reference].some(
        (value) => value.toLocaleLowerCase().includes(query)
      );
    });
  }, [search, statusFilter, submissions]);

  const selectedSubmissions = useMemo(
    () =>
      submissions.filter(
        (submission) =>
          selectedIds.has(submission.id) && submission.email.trim()
      ),
    [selectedIds, submissions]
  );
  const selectableShown = filteredSubmissions.filter((submission) =>
    submission.email.trim()
  );
  const allShownSelected =
    selectableShown.length > 0 &&
    selectableShown.every((submission) => selectedIds.has(submission.id));
  const someShownSelected = selectableShown.some((submission) =>
    selectedIds.has(submission.id)
  );

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate =
        someShownSelected && !allShownSelected;
    }
  }, [allShownSelected, someShownSelected]);

  function toggleSubmission(id) {
    if (sendingRef.current) return;
    setSelectedIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    invalidatePayload();
  }

  function toggleAllShown() {
    if (sendingRef.current) return;
    setSelectedIds((previous) => {
      const next = new Set(previous);
      for (const submission of selectableShown) {
        if (allShownSelected) next.delete(submission.id);
        else next.add(submission.id);
      }
      return next;
    });
    invalidatePayload();
  }

  function applyPreset(presetId) {
    if (sendingRef.current) return;
    setPreset(presetId);
    const selectedPreset = PRESETS.find((item) => item.id === presetId);
    if (!selectedPreset) return;
    setSubject(selectedPreset.subject);
    setBody(selectedPreset.body);
    invalidatePayload();
  }

  function updateSubject(value) {
    if (sendingRef.current) return;
    setSubject(value);
    setPreset("");
    invalidatePayload();
  }

  function updateBody(value) {
    if (sendingRef.current) return;
    setBody(value);
    setPreset("");
    invalidatePayload();
  }

  function insertToken(field, token) {
    if (sendingRef.current) return;
    const input = field === "subject" ? subjectRef.current : bodyRef.current;
    const currentValue = field === "subject" ? subject : body;
    const hasCursor =
      document.activeElement === input &&
      typeof input?.selectionStart === "number";
    const start = hasCursor ? input.selectionStart : currentValue.length;
    const end = hasCursor ? input.selectionEnd : currentValue.length;
    const inserted = `{{ ${token} }}`;
    const nextValue =
      currentValue.slice(0, start) + inserted + currentValue.slice(end);

    if (field === "subject") updateSubject(nextValue);
    else updateBody(nextValue);
  }

  const hasTemplates = Boolean(subject.trim() && body.trim());
  const canUseTemplates =
    selectedSubmissions.length > 0 && hasTemplates && !sending;

  async function handlePreview() {
    if (!canUseTemplates || previewLoading) return;
    const requestId = ++previewRequestRef.current;
    setPreviewLoading(true);
    setPreviewError("");
    setPreview(null);
    try {
      const response = await fetchWithAuth(
        "/api/admin/notifications/preview/",
        {
          method: "POST",
          body: JSON.stringify({
            submission_id: selectedSubmissions[0].id,
            subject_template: subject,
            body_template: body,
          }),
        }
      );
      if (previewRequestRef.current !== requestId) return;
      if (!response.ok) {
        const message = await responseError(
          response,
          "Failed to render the preview."
        );
        if (previewRequestRef.current === requestId) setPreviewError(message);
        return;
      }
      const data = await response.json();
      if (previewRequestRef.current === requestId) setPreview(data);
    } catch {
      if (previewRequestRef.current === requestId) {
        setPreviewError("Failed to render the preview. Please try again.");
      }
    } finally {
      if (previewRequestRef.current === requestId) setPreviewLoading(false);
    }
  }

  function openConfirmation() {
    if (!canUseTemplates) return;
    if (!batchIdRef.current) batchIdRef.current = createBatchId();
    setSendError("");
    setConfirmOpen(true);
  }

  async function sendMessages() {
    if (sendingRef.current || !canUseTemplates) return;
    if (!batchIdRef.current) batchIdRef.current = createBatchId();
    const batchId = batchIdRef.current;
    const requestedCount = selectedSubmissions.length;

    sendingRef.current = true;
    setSending(true);
    setConfirmOpen(false);
    setSendError("");
    try {
      const response = await fetchWithAuth("/api/admin/notifications/send/", {
        method: "POST",
        body: JSON.stringify({
          batch_id: batchId,
          submission_ids: selectedSubmissions.map(
            (submission) => submission.id
          ),
          subject_template: subject,
          body_template: body,
        }),
      });
      if (!response.ok || response.status !== 202) {
        setSendError(
          await responseError(
            response,
            "Failed to record the messages for delivery."
          )
        );
        return;
      }

      const result = await response.json();
      setSuccessResult({
        queued: result.queued ?? requestedCount,
        created: result.created ?? requestedCount,
      });
      setSelectedIds(new Set());
      setPreset("");
      setSubject("");
      setBody("");
      invalidatePayload();
    } catch {
      setSendError(
        "Failed to record the messages for delivery. Please try again."
      );
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  }

  if (loading) {
    return (
      <div role="status" aria-label="Loading submissions">
        <Loader />
      </div>
    );
  }

  return (
    <div className={styles.fadeIn}>
      {loadError && (
        <p className={styles.error} role="alert">
          {loadError}
        </p>
      )}
      {deepLinkError && (
        <p className={styles.error} role="alert">
          {deepLinkError}
        </p>
      )}

      {!loadError && (
        <>
          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>Recipients</h3>
            <p className={styles.hint}>
              Pending, published and rejected submissions are all eligible. Each
              selected submission produces one message to its current email
              address.
            </p>
            <div className={styles.filterGrid}>
              <label className={styles.field} htmlFor="recipient-search">
                <span className={styles.fieldLabel}>Search recipients</span>
                <input
                  id="recipient-search"
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Name, email or reference"
                />
              </label>
              <label className={styles.field} htmlFor="recipient-status">
                <span className={styles.fieldLabel}>Recipient status</span>
                <select
                  id="recipient-status"
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                >
                  <option value="">All</option>
                  <option value="pending">Pending</option>
                  <option value="approved">Published</option>
                  <option value="rejected">Rejected</option>
                </select>
              </label>
            </div>

            <div className={styles.selectionSummary}>
              <label className={styles.checkboxOption}>
                <input
                  ref={selectAllRef}
                  type="checkbox"
                  checked={allShownSelected}
                  onChange={toggleAllShown}
                  disabled={selectableShown.length === 0 || sending}
                />
                Select all shown
              </label>
              <span aria-live="polite">
                {selectedSubmissions.length} submission(s) / message(s) selected
              </span>
            </div>

            {filteredSubmissions.length === 0 ? (
              <p className={styles.emptyState}>No submissions match.</p>
            ) : (
              <ul className={styles.recipientList}>
                {filteredSubmissions.map((submission) => {
                  const hasEmail = Boolean(submission.email.trim());
                  return (
                    <li key={submission.id} className={styles.recipientRow}>
                      <label className={styles.recipientLabel}>
                        <input
                          type="checkbox"
                          aria-label={`Select ${submission.name}`}
                          checked={selectedIds.has(submission.id)}
                          onChange={() => toggleSubmission(submission.id)}
                          disabled={!hasEmail || sending}
                        />
                        <span className={styles.recipientIdentity}>
                          <strong>{submission.name}</strong>
                          <span>
                            {hasEmail
                              ? submission.email
                              : "No email address — cannot be selected"}
                          </span>
                          {submission.reference && (
                            <small>{submission.reference}</small>
                          )}
                        </span>
                      </label>
                      <span
                        className={`${styles.statusBadge} ${styles[submission.status]}`}
                      >
                        {STATUS_LABELS[submission.status] || submission.status}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className={styles.section}>
            <h3 className={styles.sectionTitle}>Message</h3>
            <div className={styles.field}>
              <label htmlFor="notification-preset">
                <span className={styles.fieldLabel}>Preset</span>
              </label>
              <select
                id="notification-preset"
                value={preset}
                onChange={(event) => applyPreset(event.target.value)}
                disabled={sending}
              >
                <option value="">Choose a preset (optional)</option>
                {PRESETS.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
              <small className={styles.hint}>
                Applying a preset replaces the current subject and body. You can
                edit both afterwards.
              </small>
            </div>

            <div className={styles.field}>
              <label htmlFor="notification-subject">
                <span className={styles.fieldLabel}>Subject template</span>
              </label>
              <input
                ref={subjectRef}
                id="notification-subject"
                value={subject}
                onChange={(event) => updateSubject(event.target.value)}
                disabled={sending}
              />
              <TokenPalette
                field="subject"
                tokens={SUBJECT_TOKENS}
                onInsert={insertToken}
                disabled={sending}
              />
            </div>

            <div className={styles.field}>
              <label htmlFor="notification-body-template">
                <span className={styles.fieldLabel}>Body template</span>
              </label>
              <textarea
                ref={bodyRef}
                id="notification-body-template"
                className={styles.bodyInput}
                value={body}
                onChange={(event) => updateBody(event.target.value)}
                rows={12}
                disabled={sending}
              />
              <TokenPalette
                field="body"
                tokens={BODY_TOKENS}
                onInsert={insertToken}
                disabled={sending}
              />
            </div>

            <p className={styles.hint}>
              Tokens use the form {"{{ name }}"}. Arrival and departure tokens
              become empty when dates are not collected or are missing; a blank
              abstract title also becomes empty. Tracking links are personal,
              may be used only in the body and must be kept private. Messages
              are plain text.
            </p>
            {!hasTemplates && (
              <p className={styles.hint}>
                Enter a non-empty subject and body to preview or send.
              </p>
            )}

            {previewError && (
              <p className={styles.error} role="alert">
                {previewError}
              </p>
            )}
            {sendError && (
              <p className={styles.error} role="alert">
                {sendError}
              </p>
            )}

            <div className={styles.actions}>
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={handlePreview}
                disabled={
                  !canUseTemplates || previewLoading || selectedIds.size === 0
                }
              >
                {previewLoading ? "Rendering..." : "PREVIEW FIRST RECIPIENT"}
              </button>
              <button
                type="button"
                className={styles.primaryButton}
                onClick={openConfirmation}
                disabled={!canUseTemplates}
              >
                {sending ? "RECORDING..." : "SEND EMAIL"}
              </button>
            </div>
          </section>

          {preview && (
            <section
              className={styles.section}
              aria-label="Message preview"
              data-testid="message-preview"
            >
              <h3 className={styles.sectionTitle}>Preview</h3>
              <p>
                <strong>Recipient:</strong> {preview.recipient}
              </p>
              <p>
                <strong>Subject:</strong> {preview.subject}
              </p>
              <pre className={styles.bodyPreview}>{preview.body}</pre>
            </section>
          )}
        </>
      )}

      <Modal
        isOpen={confirmOpen}
        title="Record messages for delivery?"
        message={`${selectedSubmissions.length} message(s) for ${selectedSubmissions.length} selected submission(s) will be recorded for delivery. Duplicate addresses receive separate emails with their own personal tracking links.`}
        confirmText="Record messages"
        onCancel={() => setConfirmOpen(false)}
        onConfirm={sendMessages}
      >
        <p className={styles.hint}>
          Retrying this unchanged request reuses one batch id so it cannot
          create duplicate outbox rows.
        </p>
      </Modal>

      <Modal
        isOpen={Boolean(successResult)}
        title="Messages recorded"
        message={
          successResult
            ? `${successResult.queued} message(s) recorded and queued for delivery (${successResult.created} new).`
            : ""
        }
        type="success"
        cancelText="Stay here"
        confirmText="View history"
        onCancel={() => setSuccessResult(null)}
        onConfirm={() => {
          setSuccessResult(null);
          onShowHistory?.();
        }}
      />
    </div>
  );
}
