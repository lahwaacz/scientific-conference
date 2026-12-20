import { fireEvent, render, screen } from "@testing-library/react";
import Modal from "./Modal";

describe("Modal accessibility and scroll locking", () => {
  beforeEach(() => {
    document.body.style.cssText = "";
  });

  afterEach(() => {
    document.body.style.cssText = "";
  });

  test("exposes dialog semantics, traps focus and restores focus on close", () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Open dialog";
    document.body.appendChild(trigger);
    trigger.focus();
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    const { rerender, unmount } = render(
      <Modal
        isOpen
        title="Test dialog"
        onConfirm={onConfirm}
        onCancel={onCancel}
      >
        <input aria-label="Name" />
      </Modal>
    );

    const dialog = screen.getByRole("dialog", { name: "Test dialog" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveFocus();

    const input = screen.getByLabelText("Name");
    input.focus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(screen.getByRole("button", { name: "Confirm" })).toHaveFocus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(input).toHaveFocus();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();

    rerender(
      <Modal
        isOpen={false}
        title="Test dialog"
        onConfirm={onConfirm}
        onCancel={onCancel}
      >
        <input aria-label="Name" />
      </Modal>
    );
    expect(trigger).toHaveFocus();
    unmount();
    trigger.remove();
  });

  test("Escape confirms notification dialogs unless the confirm is disabled", () => {
    const onConfirm = vi.fn();
    const { rerender, unmount } = render(
      <Modal isOpen title="Notice" onConfirm={onConfirm} />
    );

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onConfirm).toHaveBeenCalledTimes(1);

    rerender(
      <Modal isOpen title="Notice" onConfirm={onConfirm} confirmDisabled />
    );
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onConfirm).toHaveBeenCalledTimes(1);
    unmount();
  });

  test("reference-counts the body scroll lock and only routes keys to the top modal", () => {
    document.body.style.overflow = "auto";
    document.body.style.paddingRight = "4px";
    const firstCancel = vi.fn();
    const secondCancel = vi.fn();
    const first = render(
      <Modal isOpen title="First" onConfirm={vi.fn()} onCancel={firstCancel} />
    );
    expect(document.body.style.overflow).toBe("hidden");
    const second = render(
      <Modal
        isOpen
        title="Second"
        onConfirm={vi.fn()}
        onCancel={secondCancel}
      />
    );
    expect(screen.getByRole("dialog", { name: "Second" })).toHaveFocus();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(secondCancel).toHaveBeenCalledTimes(1);
    expect(firstCancel).not.toHaveBeenCalled();

    first.rerender(
      <Modal
        isOpen={false}
        title="First"
        onConfirm={vi.fn()}
        onCancel={firstCancel}
      />
    );
    expect(document.body.style.overflow).toBe("hidden");
    second.rerender(
      <Modal
        isOpen={false}
        title="Second"
        onConfirm={vi.fn()}
        onCancel={secondCancel}
      />
    );
    expect(document.body.style.overflow).toBe("auto");
    expect(document.body.style.paddingRight).toBe("4px");
    first.unmount();
    second.unmount();
  });

  test("supports the wide dialog variant", () => {
    const { unmount } = render(
      <Modal isOpen size="wide" title="Wide dialog" onConfirm={vi.fn()} />
    );

    expect(
      screen.getByRole("dialog", { name: "Wide dialog" }).className
    ).toMatch(/wide/);
    unmount();
  });
});
