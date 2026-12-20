import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import avatar from "../../assets/avatar.png";
import { buildMediaUrl, fetchWithAuth } from "../../utils/api";
import { contributionTypeLabel } from "../../utils/contributionTypes";
import { markProgramDirty } from "../../utils/programRefresh";
import EditSubmissionModal from "../EditSubmissionModal/EditSubmissionModal";
import Loader from "../ui/Loader/Loader";
import Modal from "../ui/Modal/Modal";
import Title from "../ui/Title/Title";
import styles from "./EditParticipants.module.css";

function hasEqualStayDates(submission) {
  return Boolean(
    submission.arrival_date &&
      submission.departure_date &&
      String(submission.arrival_date).slice(0, 10) ===
        String(submission.departure_date).slice(0, 10)
  );
}

function stayDurationLabel(submission) {
  if (submission.stay_dates_derived) return "Full conference";
  if (hasEqualStayDates(submission) || submission.stay_duration === 0) {
    return "Same day";
  }
  return `${submission.stay_duration} days`;
}

export default function EditParticipants() {
  // Linked from Participants Info: ?submission=<id> jumps to that card on
  // the All tab (scroll only — the edit modal stays closed).
  const focusSubmissionId = new URLSearchParams(useLocation().search).get(
    "submission"
  );

  const [submissions, setSubmissions] = useState([]);
  const [filter, setFilter] = useState(
    focusSubmissionId === null ? "pending" : ""
  );
  const [loading, setLoading] = useState(true);
  const [editingSubmission, setEditingSubmission] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const navigate = useNavigate();
  const scrolledToFocus = useRef(false);

  const [modal, setModal] = useState({
    isOpen: false,
    title: "",
    message: "",
    onConfirm: null,
    type: "default",
  });
  const [rejectingSubmission, setRejectingSubmission] = useState(null);
  const [rejectionMessage, setRejectionMessage] = useState("");

  function openModal(config) {
    setModal({ isOpen: true, onCancel: null, ...config });
  }
  function closeModal() {
    setModal((prev) => ({ ...prev, isOpen: false }));
  }

  useEffect(() => {
    fetchSubmissions();
  }, [filter]);

  useEffect(() => {
    if (loading || scrolledToFocus.current || focusSubmissionId === null) {
      return;
    }
    const card = document.getElementById(`submission-${focusSubmissionId}`);
    if (card) {
      scrolledToFocus.current = true;
      card.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [loading, focusSubmissionId]);

  async function fetchSubmissions() {
    setLoading(true);
    try {
      const res = await fetchWithAuth(
        `/api/admin/submissions/?status=${filter}`
      );

      if (res.ok) {
        const data = await res.json();
        setSubmissions(data);
      } else {
        const errorText = await res.text();
        openModal({
          title: "Load failed",
          message: errorText || "Failed to load submissions.",
          type: "danger",
          onConfirm: closeModal,
        });
      }
    } catch (error) {
      openModal({
        title: "Connection error",
        message: error.message || "Server is unreachable.",
        type: "danger",
        onConfirm: closeModal,
      });
    } finally {
      setLoading(false);
    }
  }

  async function publishSubmission(id) {
    try {
      const res = await fetchWithAuth(`/api/admin/submissions/${id}/publish/`, {
        method: "POST",
      });
      if (res.ok) {
        openModal({
          title: "Success",
          message: "Published successfully!",
          type: "success",
          onConfirm: closeModal,
        });
        fetchSubmissions();
      } else {
        const error = await res.json();
        openModal({
          title: "Error",
          message: error.error || "Unknown error",
          type: "danger",
          onConfirm: closeModal,
        });
      }
    } catch {
      openModal({
        title: "Connection error",
        message: "Server is unreachable.",
        type: "danger",
        onConfirm: closeModal,
      });
    }
  }

  function confirmPublish(id) {
    openModal({
      title: "Publish submission",
      message: "This will create a Participant and Abstract entry.",
      type: "default",
      onCancel: closeModal,
      onConfirm: async () => {
        closeModal();
        await publishSubmission(id);
      },
    });
  }

  async function unpublishSubmission(id) {
    try {
      const res = await fetchWithAuth(
        `/api/admin/submissions/${id}/unpublish/`,
        { method: "POST" }
      );

      if (res.ok) {
        markProgramDirty();
        openModal({
          title: "Success",
          message:
            "Unpublished successfully. The submission is pending review and can be published again.",
          onConfirm: closeModal,
        });
        fetchSubmissions();
      } else {
        const error = await res.json();
        openModal({
          title: "Unpublish failed",
          message: error.error || "Unknown error",
          onConfirm: closeModal,
        });
      }
    } catch (error) {
      openModal({
        title: "Connection error",
        message: error.message,
        onConfirm: closeModal,
      });
    }
  }

  function confirmUnpublish(id) {
    openModal({
      title: "Unpublish submission",
      message:
        "This removes the published Participant, Abstract, and any scheduled talk from the public site. The submission stays here as pending so you can edit and republish it.",
      onCancel: closeModal,
      onConfirm: async () => {
        closeModal();
        await unpublishSubmission(id);
      },
    });
  }

  async function rejectSubmission(id, message) {
    try {
      const res = await fetchWithAuth(`/api/admin/submissions/${id}/reject/`, {
        method: "POST",
        body: JSON.stringify({ message }),
      });

      if (res.ok) {
        openModal({
          title: "Registration rejected",
          message:
            "The submission stays stored but is hidden from the review workflow. The participant can read your message on their tracking page.",
          type: "success",
          onConfirm: closeModal,
        });
        fetchSubmissions();
      } else {
        const error = await res.json();
        openModal({
          title: "Reject failed",
          message: error.error || "Unknown error",
          type: "danger",
          onConfirm: closeModal,
        });
      }
    } catch (error) {
      openModal({
        title: "Connection error",
        message: error.message || "Server is unreachable.",
        type: "danger",
        onConfirm: closeModal,
      });
    }
  }

  function openRejectModal(submission) {
    setRejectionMessage("");
    setRejectingSubmission(submission);
  }

  function closeRejectModal() {
    setRejectingSubmission(null);
    setRejectionMessage("");
  }

  async function restoreSubmission(id) {
    try {
      const res = await fetchWithAuth(`/api/admin/submissions/${id}/restore/`, {
        method: "POST",
      });

      if (res.ok) {
        openModal({
          title: "Submission restored",
          message: "The submission is back in the pending review queue.",
          type: "success",
          onConfirm: closeModal,
        });
        fetchSubmissions();
      } else {
        const error = await res.json();
        openModal({
          title: "Restore failed",
          message: error.error || "Unknown error",
          type: "danger",
          onConfirm: closeModal,
        });
      }
    } catch (error) {
      openModal({
        title: "Connection error",
        message: error.message || "Server is unreachable.",
        type: "danger",
        onConfirm: closeModal,
      });
    }
  }

  function confirmRestore(id) {
    openModal({
      title: "Restore submission",
      message:
        "Move this rejected submission back to the pending review queue?",
      onCancel: closeModal,
      onConfirm: async () => {
        closeModal();
        await restoreSubmission(id);
      },
    });
  }

  function formatDate(dateString) {
    return new Date(dateString).toLocaleDateString("en-US", {
      year: "numeric",
      month: "long",
      day: "numeric",
    });
  }

  function getStatusDisplay(status) {
    if (status === "approved") return "published";
    return status;
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    // Fallback for browsers without the async clipboard API.
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    document.execCommand("copy");
    textarea.remove();
  }

  async function handleCopyTrackingLink(sub) {
    const url = `${window.location.origin}${window.location.pathname}#/track/${sub.tracking_token}`;
    try {
      await copyTextToClipboard(url);
    } catch {
      openModal({
        title: "Copy failed",
        message: url,
        type: "danger",
        onConfirm: closeModal,
      });
      return;
    }
    setCopiedId(sub.id);
    setTimeout(() => setCopiedId(null), 2000);
  }

  function getPhotoUrl(photoPath) {
    return buildMediaUrl(photoPath);
  }

  function handleSaveSubmission(updatedSubmission) {
    markProgramDirty();
    setSubmissions((prev) =>
      prev.map((sub) =>
        sub.id === updatedSubmission.id ? updatedSubmission : sub
      )
    );
  }

  const filterButtons = (
    <div className={styles.filterButtons}>
      <button
        className={filter === "pending" ? styles.active : ""}
        onClick={() => setFilter("pending")}
      >
        Pending
      </button>
      <button
        className={filter === "approved" ? styles.active : ""}
        onClick={() => setFilter("approved")}
      >
        Published
      </button>
      <button
        className={filter === "rejected" ? styles.active : ""}
        onClick={() => setFilter("rejected")}
      >
        Rejected
      </button>
      <button
        className={filter === "" ? styles.active : ""}
        onClick={() => setFilter("")}
      >
        All
      </button>
    </div>
  );

  return (
    <div className={styles.container}>
      <button
        onClick={() => navigate("/admin-panel")}
        className={styles.backBtn}
      >
        ← Back
      </button>
      <Title text="Participant Submissions" />
      {filterButtons}

      {loading ? (
        <Loader />
      ) : (
        <div className={styles.fadeIn}>
          {submissions.length === 0 ? (
            <div className={styles.noDataContainer}>
              <p className={styles.noData}>No submissions found</p>
            </div>
          ) : (
            <div className={styles.submissionsGrid}>
              {submissions.map((sub) => (
                <div
                  key={sub.id}
                  id={`submission-${sub.id}`}
                  className={styles.submissionCard}
                >
                  <div className={styles.cardHeader}>
                    <div className={styles.headerLeft}>
                      <img
                        src={sub.photo ? getPhotoUrl(sub.photo) : avatar}
                        alt={sub.name}
                        className={styles.participantPhoto}
                        onError={(e) => {
                          e.target.src = avatar;
                        }}
                      />
                      <div>
                        <h3>{sub.name}</h3>
                        <p className={styles.email}>{sub.email}</p>
                        {sub.participant_reference && (
                          <p className={styles.reference}>
                            {sub.participant_reference}
                          </p>
                        )}
                      </div>
                    </div>
                    <span className={`${styles.badge} ${styles[sub.status]}`}>
                      {getStatusDisplay(sub.status)}
                    </span>
                  </div>

                  <div className={styles.cardBody}>
                    <div className={styles.infoRow}>
                      <strong>Affiliation:</strong>
                      <span>{sub.affiliation}</span>
                    </div>
                    <div className={styles.infoRow}>
                      <strong>Participation:</strong>
                      <span>
                        {contributionTypeLabel(sub.contribution_type)}
                      </span>
                    </div>
                    <div className={styles.infoRow}>
                      <strong>Title:</strong>
                      <span
                        className={!sub.abstract_title ? styles.emptyValue : ""}
                      >
                        {sub.abstract_title || "—"}
                      </span>
                    </div>
                    <div className={styles.abstractSection}>
                      <strong>Abstract:</strong>
                      {sub.abstract_text ? (
                        <p className={styles.abstractText}>
                          {sub.abstract_text.length > 200
                            ? `${sub.abstract_text.substring(0, 200)}...`
                            : sub.abstract_text}
                        </p>
                      ) : (
                        <p
                          className={`${styles.abstractText} ${styles.emptyValue}`}
                        >
                          —
                        </p>
                      )}
                    </div>
                    {sub.additional_authors && (
                      <div className={styles.infoRow}>
                        <strong>Co-authors:</strong>
                        <span>{sub.additional_authors}</span>
                      </div>
                    )}
                  </div>

                  {sub.status === "rejected" && sub.rejection_message && (
                    <div className={styles.rejectionNote}>
                      <strong>Participant message:</strong>
                      <p>{sub.rejection_message}</p>
                    </div>
                  )}

                  <div className={styles.cardFooter}>
                    <div className={styles.datesSection}>
                      {hasEqualStayDates(sub) ? (
                        <div className={styles.dateInfo}>
                          <strong>Date:</strong>
                          <span>{formatDate(sub.arrival_date)}</span>
                        </div>
                      ) : (
                        <>
                          <div className={styles.dateInfo}>
                            <strong>Arrival:</strong>
                            <span>{formatDate(sub.arrival_date)}</span>
                          </div>
                          <div className={styles.dateInfo}>
                            <strong>Departure:</strong>
                            <span>{formatDate(sub.departure_date)}</span>
                          </div>
                        </>
                      )}
                      <div className={styles.dateInfo}>
                        <strong>Stay:</strong>
                        <span>{stayDurationLabel(sub)}</span>
                      </div>
                    </div>
                    <div className={styles.metadata}>
                      <small>Submitted: {formatDate(sub.submitted_at)}</small>
                    </div>
                    <div className={styles.cardActions}>
                      <button
                        className={styles.emailBtn}
                        onClick={() =>
                          navigate(
                            `/admin-panel/notifications?submission=${sub.id}`
                          )
                        }
                      >
                        Email participant
                      </button>
                      {sub.status === "pending" && (
                        <>
                          <button
                            className={styles.publishBtn}
                            onClick={() => confirmPublish(sub.id)}
                          >
                            Publish
                          </button>
                          <button
                            className={styles.rejectBtn}
                            onClick={() => openRejectModal(sub)}
                          >
                            Reject registration
                          </button>
                        </>
                      )}
                      {sub.status === "approved" && (
                        <button
                          className={styles.unpublishBtn}
                          onClick={() => confirmUnpublish(sub.id)}
                        >
                          Unpublish
                        </button>
                      )}
                      {sub.status === "rejected" && (
                        <button
                          className={styles.restoreBtn}
                          onClick={() => confirmRestore(sub.id)}
                        >
                          Restore
                        </button>
                      )}
                      {sub.status !== "rejected" && (
                        <button
                          className={styles.editBtn}
                          onClick={() => setEditingSubmission(sub)}
                        >
                          Edit
                        </button>
                      )}
                      {sub.tracking_token && (
                        <button
                          className={styles.copyBtn}
                          onClick={() => handleCopyTrackingLink(sub)}
                        >
                          {copiedId === sub.id
                            ? "Link copied"
                            : "Copy tracking link"}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {editingSubmission && (
        <EditSubmissionModal
          submission={editingSubmission}
          onClose={() => setEditingSubmission(null)}
          onSave={handleSaveSubmission}
        />
      )}
      {rejectingSubmission && (
        <Modal
          isOpen
          title="Reject registration"
          message="This keeps the submission stored but removes it from the review workflow. The participant will see your message on their tracking page and can no longer edit the submission."
          confirmText="Reject"
          onCancel={closeRejectModal}
          onConfirm={async () => {
            const id = rejectingSubmission.id;
            const message = rejectionMessage;
            closeRejectModal();
            await rejectSubmission(id, message);
          }}
        >
          <label
            className={styles.rejectMessageLabel}
            htmlFor="rejection-message"
          >
            Message for participant (optional)
          </label>
          <textarea
            id="rejection-message"
            className={styles.rejectMessageInput}
            value={rejectionMessage}
            onChange={(event) => setRejectionMessage(event.target.value)}
            rows={4}
          />
        </Modal>
      )}
      <Modal
        isOpen={modal.isOpen}
        title={modal.title}
        message={modal.message}
        onConfirm={modal.onConfirm}
        onCancel={modal.onCancel}
      />
    </div>
  );
}
