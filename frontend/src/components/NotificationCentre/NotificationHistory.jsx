import { useEffect, useRef, useState } from "react";
import { fetchWithAuth } from "../../utils/api";
import { formatFieldErrors } from "../../utils/formatFieldErrors";
import Loader from "../ui/Loader/Loader";
import Modal from "../ui/Modal/Modal";
import styles from "./NotificationCentre.module.css";

const KIND_LABELS = {
  submission_received: "Submission received",
  submission_updated: "Submission updated",
  submission_published: "Submission published",
  manual: "Manual message",
};
const STATUS_LABELS = {
  pending: "Pending",
  sending: "Sending",
  retrying: "Retrying",
  sent: "Sent",
  failed: "Failed",
  skipped: "Skipped",
};
const RESENDABLE_STATUSES = new Set(["pending", "failed"]);

async function responseError(response, fallback) {
  try {
    const details = formatFieldErrors(await response.json());
    return details || fallback;
  } catch {
    return fallback;
  }
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export default function NotificationHistory({ active = true }) {
  const [notifications, setNotifications] = useState([]);
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [detailOpen, setDetailOpen] = useState(false);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [resendTarget, setResendTarget] = useState(null);
  const [resending, setResending] = useState(false);
  const [resendError, setResendError] = useState("");
  const [notice, setNotice] = useState(null);

  const historyRequestRef = useRef(0);
  const detailRequestRef = useRef(0);
  const resendingRef = useRef(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      historyRequestRef.current += 1;
      detailRequestRef.current += 1;
    };
  }, []);

  async function fetchHistory() {
    const requestId = ++historyRequestRef.current;
    const params = new URLSearchParams({ limit: "100" });
    if (kind) params.set("kind", kind);
    if (status) params.set("status", status);

    setLoading(true);
    setError("");
    try {
      const response = await fetchWithAuth(
        `/api/admin/notifications/?${params.toString()}`
      );
      if (!response.ok) {
        throw new Error(
          await responseError(response, "Failed to load notification history.")
        );
      }
      const data = await response.json();
      if (mountedRef.current && requestId === historyRequestRef.current) {
        setNotifications(data);
      }
    } catch (loadError) {
      if (mountedRef.current && requestId === historyRequestRef.current) {
        setError(loadError.message || "Failed to load notification history.");
      }
    } finally {
      if (mountedRef.current && requestId === historyRequestRef.current) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    if (!active) return;
    fetchHistory();
  }, [active, kind, status]);

  async function loadDetail(id) {
    const requestId = ++detailRequestRef.current;
    setDetailOpen(true);
    setDetail(null);
    setDetailError("");
    setDetailLoading(true);
    try {
      const response = await fetchWithAuth(`/api/admin/notifications/${id}/`);
      if (!response.ok) {
        throw new Error(
          await responseError(response, "Failed to load notification details.")
        );
      }
      const data = await response.json();
      if (mountedRef.current && requestId === detailRequestRef.current) {
        setDetail(data);
      }
    } catch (loadError) {
      if (mountedRef.current && requestId === detailRequestRef.current) {
        setDetailError(
          loadError.message || "Failed to load notification details."
        );
      }
    } finally {
      if (mountedRef.current && requestId === detailRequestRef.current) {
        setDetailLoading(false);
      }
    }
  }

  function closeDetail() {
    detailRequestRef.current += 1;
    setDetailOpen(false);
    setDetail(null);
    setDetailError("");
    setDetailLoading(false);
  }

  function openResend(notification) {
    setResendError("");
    setResendTarget(notification);
  }

  async function resendNotification() {
    if (!resendTarget || resendingRef.current) return;
    const target = resendTarget;
    resendingRef.current = true;
    setResending(true);
    setResendError("");

    try {
      const response = await fetchWithAuth(
        `/api/admin/notifications/${target.id}/resend/`,
        { method: "POST" }
      );
      if (!response.ok) {
        const fallback =
          response.status === 409
            ? "Only pending or failed notifications can be resent."
            : response.status === 404
              ? "The notification no longer exists."
              : "Failed to requeue the notification.";
        setResendError(await responseError(response, fallback));
        return;
      }

      setResendTarget(null);
      setNotice({
        title: "Notification requeued",
        message:
          "The notification was requeued for delivery. Its attempt count was not reset.",
      });
      const refreshes = [fetchHistory()];
      if (detailOpen && detail?.id === target.id) {
        refreshes.push(loadDetail(target.id));
      }
      await Promise.all(refreshes);
    } catch {
      setResendError("Failed to requeue the notification. Please try again.");
    } finally {
      resendingRef.current = false;
      setResending(false);
    }
  }

  return (
    <div className={styles.fadeIn}>
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Notification history</h3>
        <div className={styles.filterGrid}>
          <label className={styles.field} htmlFor="notification-kind">
            <span className={styles.fieldLabel}>Kind</span>
            <select
              id="notification-kind"
              value={kind}
              onChange={(event) => setKind(event.target.value)}
            >
              <option value="">All</option>
              {Object.entries(KIND_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.field} htmlFor="notification-status">
            <span className={styles.fieldLabel}>Status</span>
            <select
              id="notification-status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option value="">All</option>
              {Object.entries(STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className={styles.hint}>
          Showing the most recent {notifications.length} notification(s), capped
          at 100. Inline delivery may run immediately; outbox delivery is
          handled by the drain. Requeueing preserves the attempt count.
        </p>

        {loading ? (
          <div role="status" aria-label="Loading notification history">
            <Loader />
          </div>
        ) : error ? (
          <p className={styles.error} role="alert">
            {error}
          </p>
        ) : notifications.length === 0 ? (
          <p className={styles.emptyState}>No notifications yet</p>
        ) : (
          <div className={styles.tableWrapper}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th>Created</th>
                  <th>Kind / audience</th>
                  <th>Recipient</th>
                  <th>Subject</th>
                  <th>Status</th>
                  <th>Attempts</th>
                  <th>Submission</th>
                  <th>Sender</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {notifications.map((notification) => (
                  <tr
                    key={notification.id}
                    tabIndex={0}
                    aria-label={`View notification ${notification.subject}`}
                    onClick={() => loadDetail(notification.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        loadDetail(notification.id);
                      }
                    }}
                  >
                    <td>{formatDate(notification.created_at)}</td>
                    <td>
                      <span className={styles.tableStack}>
                        <span>
                          {KIND_LABELS[notification.kind] || notification.kind}
                        </span>
                        <small>{notification.audience}</small>
                      </span>
                    </td>
                    <td className={styles.recipientCell}>
                      {notification.recipient}
                    </td>
                    <td>{notification.subject}</td>
                    <td>
                      <span
                        className={`${styles.statusBadge} ${styles[notification.status]}`}
                      >
                        {STATUS_LABELS[notification.status] ||
                          notification.status}
                      </span>
                    </td>
                    <td>{notification.attempts}</td>
                    <td>{notification.submission?.reference || "—"}</td>
                    <td>{notification.created_by?.username || "—"}</td>
                    <td>
                      <div className={styles.tableActions}>
                        <button
                          type="button"
                          className={styles.tableButton}
                          onClick={(event) => {
                            event.stopPropagation();
                            loadDetail(notification.id);
                          }}
                          onKeyDown={(event) => event.stopPropagation()}
                        >
                          Details
                        </button>
                        {RESENDABLE_STATUSES.has(notification.status) && (
                          <button
                            type="button"
                            className={styles.tableButton}
                            onClick={(event) => {
                              event.stopPropagation();
                              openResend(notification);
                            }}
                            onKeyDown={(event) => event.stopPropagation()}
                          >
                            Resend
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <Modal
        isOpen={detailOpen}
        title="Notification details"
        confirmText="Close"
        size="wide"
        onConfirm={closeDetail}
      >
        {detailLoading ? (
          <div role="status" aria-label="Loading notification details">
            <Loader />
          </div>
        ) : detailError ? (
          <p className={styles.error} role="alert">
            {detailError}
          </p>
        ) : (
          detail && (
            <div
              className={styles.detailContent}
              data-testid="notification-detail-content"
            >
              <dl className={styles.detailList}>
                <div>
                  <dt>Recipient</dt>
                  <dd>{detail.recipient}</dd>
                </div>
                <div>
                  <dt>Subject</dt>
                  <dd>{detail.subject}</dd>
                </div>
                <div>
                  <dt>Status</dt>
                  <dd>{STATUS_LABELS[detail.status] || detail.status}</dd>
                </div>
                <div>
                  <dt>Created</dt>
                  <dd>{formatDate(detail.created_at)}</dd>
                </div>
                <div>
                  <dt>Sent</dt>
                  <dd>{formatDate(detail.sent_at)}</dd>
                </div>
                <div>
                  <dt>Submission</dt>
                  <dd>{detail.submission?.reference || "—"}</dd>
                </div>
                <div>
                  <dt>Sender</dt>
                  <dd>{detail.created_by?.username || "—"}</dd>
                </div>
              </dl>
              <h4 className={styles.detailHeading}>Body</h4>
              <pre
                className={styles.bodyPreview}
                data-testid="notification-body"
              >
                {detail.body}
              </pre>
              {detail.last_error && (
                <>
                  <h4 className={styles.detailHeading}>Last error</h4>
                  <pre
                    className={styles.errorDetail}
                    data-testid="notification-last-error"
                  >
                    {detail.last_error}
                  </pre>
                </>
              )}
              {RESENDABLE_STATUSES.has(detail.status) && (
                <button
                  type="button"
                  className={styles.secondaryButton}
                  onClick={() => openResend(detail)}
                >
                  Resend
                </button>
              )}
            </div>
          )
        )}
      </Modal>

      <Modal
        isOpen={Boolean(resendTarget)}
        title="Requeue notification?"
        message="This pending or failed notification will be recorded for another delivery attempt. The attempt count is preserved."
        confirmText={resending ? "Requeueing..." : "Requeue"}
        confirmDisabled={resending}
        onCancel={resending ? null : () => setResendTarget(null)}
        onConfirm={resendNotification}
      >
        {resendError && (
          <p className={styles.error} role="alert">
            {resendError}
          </p>
        )}
      </Modal>

      <Modal
        isOpen={Boolean(notice)}
        title={notice?.title || ""}
        message={notice?.message || ""}
        type="success"
        onConfirm={() => setNotice(null)}
      />
    </div>
  );
}
