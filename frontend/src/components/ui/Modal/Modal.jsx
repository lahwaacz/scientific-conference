import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import styles from "./Modal.module.css";

let activeModalCount = 0;
let previousBodyStyle = null;
let modalStack = [];

function lockBodyScroll() {
  if (activeModalCount === 0) {
    previousBodyStyle = {
      overflow: document.body.style.overflow,
      paddingRight: document.body.style.paddingRight,
    };
    const scrollbarWidth =
      window.innerWidth - document.documentElement.clientWidth;
    document.body.style.overflow = "hidden";
    document.body.style.paddingRight = `${scrollbarWidth}px`;
  }
  activeModalCount += 1;
}

function unlockBodyScroll() {
  activeModalCount = Math.max(0, activeModalCount - 1);
  if (activeModalCount === 0 && previousBodyStyle) {
    document.body.style.overflow = previousBodyStyle.overflow;
    document.body.style.paddingRight = previousBodyStyle.paddingRight;
    previousBodyStyle = null;
  }
}

export default function Modal({
  isOpen,
  title,
  message,
  confirmText,
  confirmDisabled = false,
  cancelText = "Cancel",
  onConfirm,
  onCancel,
  type = "default",
  size = "default",
  children,
}) {
  const isNotification = !onCancel;
  const confirmLabel = confirmText ?? (isNotification ? "OK" : "Confirm");
  const modalRef = useRef(null);
  const modalTokenRef = useRef(null);
  if (modalTokenRef.current === null) modalTokenRef.current = Symbol("modal");
  const titleId = useId();

  useEffect(() => {
    if (!isOpen) return undefined;
    const token = modalTokenRef.current;
    modalStack.push(token);
    lockBodyScroll();
    return () => {
      modalStack = modalStack.filter((entry) => entry !== token);
      unlockBodyScroll();
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function onKeyDown(event) {
      if (event.key !== "Escape") return;
      if (modalStack[modalStack.length - 1] !== modalTokenRef.current) return;
      if (onCancel) {
        onCancel();
      } else if (onConfirm && !confirmDisabled) {
        onConfirm();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onCancel, onConfirm, confirmDisabled]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const modal = modalRef.current;
    if (!modal) return undefined;

    const previousFocus =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    modal.focus();

    function trapTab(event) {
      if (event.key !== "Tab") return;
      if (modalStack[modalStack.length - 1] !== modalTokenRef.current) return;
      const focusables = Array.from(
        modal.querySelectorAll(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => !el.disabled);
      const first = focusables[0];
      const last = focusables[focusables.length - 1];

      if (!modal.contains(document.activeElement)) {
        event.preventDefault();
        (first || modal).focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        (first || modal).focus();
      } else if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        (last || modal).focus();
      }
    }

    document.addEventListener("keydown", trapTab);
    return () => {
      document.removeEventListener("keydown", trapTab);
      if (previousFocus?.isConnected) {
        previousFocus.focus();
      }
    };
  }, [isOpen]);

  if (!isOpen) return null;

  return createPortal(
    <div className={styles.overlay}>
      <div
        ref={modalRef}
        className={`${styles.modal} ${styles[type]} ${size === "wide" ? styles.wide : ""}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={title ? titleId : undefined}
        aria-label={title ? undefined : "Dialog"}
        tabIndex={-1}
      >
        {title && (
          <h3 id={titleId} className={styles.title}>
            {title}
          </h3>
        )}
        {message && <p className={styles.message}>{message}</p>}
        {children}

        <div className={styles.actions}>
          {onCancel && (
            <button onClick={onCancel} className={styles.cancelBtn}>
              {cancelText}
            </button>
          )}
          {onConfirm && (
            <button
              onClick={onConfirm}
              className={styles.confirmBtn}
              disabled={confirmDisabled}
            >
              {confirmLabel}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
