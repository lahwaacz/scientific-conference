import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import Title from "../ui/Title/Title";
import NotificationComposer from "./NotificationComposer";
import NotificationHistory from "./NotificationHistory";
import styles from "./NotificationCentre.module.css";
import NotificationSettings from "./NotificationSettings";

const TABS = [
  { id: "settings", label: "Settings" },
  { id: "compose", label: "Send email" },
  { id: "history", label: "History" },
];

export default function NotificationCentre() {
  const location = useLocation();
  const focusSubmissionId = new URLSearchParams(location.search).get(
    "submission"
  );
  const initialTab = focusSubmissionId === null ? "settings" : "compose";
  const [activeTab, setActiveTab] = useState(initialTab);
  const [visitedTabs, setVisitedTabs] = useState(() => new Set([initialTab]));

  function selectTab(tab) {
    setActiveTab(tab);
    setVisitedTabs((previous) => {
      if (previous.has(tab)) return previous;
      return new Set([...previous, tab]);
    });
  }

  useEffect(() => {
    if (focusSubmissionId !== null) selectTab("compose");
  }, [focusSubmissionId]);

  return (
    <div className={styles.container}>
      <Link to="/admin-panel" className={styles.backButton}>
        ← Back
      </Link>
      <Title text="Notification Centre" />
      <p className={styles.intro}>
        Manage organizer copies, send personal plain-text messages and inspect
        the conference notification outbox.
      </p>

      <div className={styles.tabs} role="tablist" aria-label="Notifications">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            id={`notification-tab-${tab.id}`}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            aria-controls={`notification-panel-${tab.id}`}
            className={activeTab === tab.id ? styles.activeTab : styles.tab}
            onClick={() => selectTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {visitedTabs.has("settings") && (
        <section
          id="notification-panel-settings"
          role="tabpanel"
          aria-labelledby="notification-tab-settings"
          className={styles.tabPanel}
          hidden={activeTab !== "settings"}
        >
          <NotificationSettings />
        </section>
      )}

      {visitedTabs.has("compose") && (
        <section
          id="notification-panel-compose"
          role="tabpanel"
          aria-labelledby="notification-tab-compose"
          className={styles.tabPanel}
          hidden={activeTab !== "compose"}
        >
          <NotificationComposer
            focusSubmissionId={focusSubmissionId}
            onShowHistory={() => selectTab("history")}
          />
        </section>
      )}

      {visitedTabs.has("history") && (
        <section
          id="notification-panel-history"
          role="tabpanel"
          aria-labelledby="notification-tab-history"
          className={styles.tabPanel}
          hidden={activeTab !== "history"}
        >
          <NotificationHistory active={activeTab === "history"} />
        </section>
      )}
    </div>
  );
}
