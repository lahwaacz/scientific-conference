import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchWithAuth } from "../../utils/api";
import { formatFieldErrors } from "../../utils/formatFieldErrors";
import Loader from "../ui/Loader/Loader";
import styles from "./NotificationCentre.module.css";

async function responseError(response, fallback) {
  try {
    const details = formatFieldErrors(await response.json());
    return details || fallback;
  } catch {
    return fallback;
  }
}

export default function NotificationSettings() {
  const [preferences, setPreferences] = useState(null);
  const [savedFlags, setSavedFlags] = useState({
    notify_submission_received: false,
    notify_submission_updated: false,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadPreferences() {
      try {
        const response = await fetchWithAuth(
          "/api/admin/notification-preferences/me/"
        );
        if (!response.ok) {
          throw new Error(
            await responseError(
              response,
              "Failed to load notification settings."
            )
          );
        }
        const data = await response.json();
        if (active) {
          setPreferences(data);
          setSavedFlags({
            notify_submission_received: Boolean(
              data.notify_submission_received
            ),
            notify_submission_updated: Boolean(data.notify_submission_updated),
          });
        }
      } catch (loadError) {
        if (active) {
          setError(
            loadError.message || "Failed to load notification settings."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    loadPreferences();
    return () => {
      active = false;
    };
  }, []);

  const blankAccountEmail = Boolean(
    preferences && !preferences.account_email?.trim()
  );
  const hasEnabledPreferences = Boolean(
    preferences?.notify_submission_received ||
      preferences?.notify_submission_updated
  );
  const flagsChanged = Boolean(
    preferences &&
      (Boolean(preferences.notify_submission_received) !==
        savedFlags.notify_submission_received ||
        Boolean(preferences.notify_submission_updated) !==
          savedFlags.notify_submission_updated)
  );
  const saveBlockedByBlankEmail =
    blankAccountEmail && (hasEnabledPreferences || !flagsChanged);

  function handleToggle(event) {
    const { name, checked } = event.target;
    setPreferences((previous) => ({ ...previous, [name]: checked }));
    setSaved(false);
    setError("");
  }

  async function handleSave(event) {
    event.preventDefault();
    if (!preferences || saving || saveBlockedByBlankEmail) return;

    setSaving(true);
    setSaved(false);
    setError("");
    try {
      const response = await fetchWithAuth(
        "/api/admin/notification-preferences/me/",
        {
          method: "PATCH",
          body: JSON.stringify({
            notify_submission_received: preferences.notify_submission_received,
            notify_submission_updated: preferences.notify_submission_updated,
          }),
        }
      );
      if (!response.ok) {
        setError(
          await responseError(response, "Failed to save notification settings.")
        );
        return;
      }
      const data = await response.json();
      setPreferences(data);
      setSavedFlags({
        notify_submission_received: Boolean(data.notify_submission_received),
        notify_submission_updated: Boolean(data.notify_submission_updated),
      });
      setSaved(true);
    } catch {
      setError("Failed to save notification settings. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div role="status" aria-label="Loading notification settings">
        <Loader />
      </div>
    );
  }

  if (!preferences) {
    return (
      <p className={styles.error} role="alert">
        {error || "Failed to load notification settings."}
      </p>
    );
  }

  return (
    <div className={styles.fadeIn}>
      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>Global Information Desk</h3>
        <p className={styles.readOnlyValue}>
          {preferences?.info_desk_email?.trim() ||
            "No information desk address configured"}
        </p>
        <p className={styles.hint}>
          When configured, this address receives token-free organizer copies of
          submission received and updated events. The address is shared by all
          managers and is edited in Footer settings.
        </p>
        <Link
          to="/admin-panel/edit-web-info/footer"
          className={styles.secondaryLink}
        >
          Edit in Edit Web Info → Footer
        </Link>
      </section>

      <form className={styles.form} onSubmit={handleSave}>
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>My notifications</h3>
          <div className={styles.field}>
            <span className={styles.fieldLabel}>Account email</span>
            <p className={styles.readOnlyValue}>
              {preferences?.account_email?.trim() ||
                "No account email address configured"}
            </p>
          </div>

          {blankAccountEmail && (
            <p className={styles.warning} role="alert">
              Set an email address on your account before enabling
              notifications.
              {hasEnabledPreferences &&
                " Existing notifications can still be turned off."}
            </p>
          )}

          <p className={styles.hint}>
            Organizer copies never contain tracking links. These preferences
            affect future events only; changing them does not add recipients to
            messages already in the outbox.
          </p>

          <label className={styles.checkboxOption}>
            <input
              type="checkbox"
              name="notify_submission_received"
              checked={Boolean(preferences?.notify_submission_received)}
              onChange={handleToggle}
              disabled={
                saving ||
                (blankAccountEmail && !preferences?.notify_submission_received)
              }
            />
            New submission received
          </label>
          <label className={styles.checkboxOption}>
            <input
              type="checkbox"
              name="notify_submission_updated"
              checked={Boolean(preferences?.notify_submission_updated)}
              onChange={handleToggle}
              disabled={
                saving ||
                (blankAccountEmail && !preferences?.notify_submission_updated)
              }
            />
            Participant updated submission
          </label>
        </section>

        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}

        <div className={styles.actions}>
          {saved && (
            <span className={styles.savedMsg} role="status">
              ✓ Saved successfully
            </span>
          )}
          <button
            type="submit"
            className={styles.primaryButton}
            disabled={saving || saveBlockedByBlankEmail || !preferences}
          >
            {saving ? "Saving..." : "SAVE CHANGES"}
          </button>
        </div>
      </form>
    </div>
  );
}
