import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setTestLocation } from "../../testUtils/reactRouterDomStub";
import { fetchWithAuth } from "../../utils/api";
import NotificationCentre from "./NotificationCentre";

vi.mock("../../utils/api", async () => ({
  ...(await vi.importActual("../../utils/api")),
  fetchWithAuth: vi.fn(),
}));

const preferences = {
  account_email: "manager@example.org",
  info_desk_email: "desk@example.org",
  notify_submission_received: false,
  notify_submission_updated: false,
};

const pendingSubmission = {
  id: 1,
  name: "Pending Person",
  email: "pending@example.org",
  participant_reference: "wsc-0001",
  status: "pending",
};
const rejectedSubmission = {
  id: 3,
  name: "Rejected Person",
  email: "rejected@example.org",
  participant_reference: "wsc-0003",
  status: "rejected",
};

function jsonResponse(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  };
}

function mockSubmissionLists() {
  fetchWithAuth
    .mockResolvedValueOnce(jsonResponse([pendingSubmission]))
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse([rejectedSubmission]));
}

async function renderSettings(loadedPreferences = preferences) {
  fetchWithAuth.mockResolvedValueOnce(jsonResponse(loadedPreferences));
  const view = render(<NotificationCentre />);
  await screen.findByRole("checkbox", { name: "New submission received" });
  return view;
}

describe("NotificationCentre settings and navigation", () => {
  beforeEach(() => {
    fetchWithAuth.mockReset();
    setTestLocation({ pathname: "/admin-panel/notifications", search: "" });
  });

  test("loads Settings by default and renders read-only addresses and defaults", async () => {
    await renderSettings({ ...preferences, info_desk_email: "" });

    expect(fetchWithAuth).toHaveBeenCalledTimes(1);
    expect(fetchWithAuth).toHaveBeenCalledWith(
      "/api/admin/notification-preferences/me/"
    );
    expect(
      screen.getByText("No information desk address configured")
    ).toBeInTheDocument();
    expect(screen.getByText("manager@example.org")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Edit in Edit Web Info → Footer" })
    ).toHaveAttribute("href", "/admin-panel/edit-web-info/footer");
    expect(
      screen.getByRole("checkbox", { name: "New submission received" })
    ).not.toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Participant updated submission" })
    ).not.toBeChecked();
    expect(screen.getByRole("tab", { name: "Settings" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
  });

  test("saves both preference flags and refreshes the form from the response", async () => {
    const { container } = await renderSettings();
    fireEvent.click(
      screen.getByRole("checkbox", { name: "New submission received" })
    );
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({
        ...preferences,
        notify_submission_received: true,
        notify_submission_updated: true,
      })
    );

    fireEvent.submit(container.querySelector("form"));

    expect(await screen.findByText("✓ Saved successfully")).toBeInTheDocument();
    const call = fetchWithAuth.mock.calls[1];
    expect(call[0]).toBe("/api/admin/notification-preferences/me/");
    expect(call[1].method).toBe("PATCH");
    expect(JSON.parse(call[1].body)).toEqual({
      notify_submission_received: true,
      notify_submission_updated: false,
    });
    expect(
      screen.getByRole("checkbox", { name: "Participant updated submission" })
    ).toBeChecked();
  });

  test("shows formatted save errors and clears them after an edit", async () => {
    const { container } = await renderSettings();
    fireEvent.click(
      screen.getByRole("checkbox", { name: "New submission received" })
    );
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse(
        {
          notify_submission_received: ["Preference is unavailable."],
          non_field_errors: ["Contact an administrator."],
        },
        400
      )
    );

    fireEvent.submit(container.querySelector("form"));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "notify_submission_received: Preference is unavailable."
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Contact an administrator."
    );
    fireEvent.click(
      screen.getByRole("checkbox", { name: "New submission received" })
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  test("disables opt-in controls and saving when the account email is blank", async () => {
    await renderSettings({ ...preferences, account_email: "  " });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Set an email address on your account"
    );
    expect(
      screen.getByRole("checkbox", { name: "New submission received" })
    ).toBeDisabled();
    expect(
      screen.getByRole("checkbox", { name: "Participant updated submission" })
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "SAVE CHANGES" })).toBeDisabled();
  });

  test("allows turning off stored opt-ins with a blank account email", async () => {
    const { container } = await renderSettings({
      ...preferences,
      account_email: "",
      notify_submission_received: true,
      notify_submission_updated: true,
    });
    const received = screen.getByRole("checkbox", {
      name: "New submission received",
    });
    const updated = screen.getByRole("checkbox", {
      name: "Participant updated submission",
    });
    const save = screen.getByRole("button", { name: "SAVE CHANGES" });

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Existing notifications can still be turned off."
    );
    expect(received).toBeEnabled();
    expect(updated).toBeEnabled();
    expect(save).toBeDisabled();

    fireEvent.click(received);
    expect(save).toBeDisabled();
    fireEvent.click(updated);
    expect(save).toBeEnabled();

    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({
        ...preferences,
        account_email: "",
        notify_submission_received: false,
        notify_submission_updated: false,
      })
    );
    fireEvent.submit(container.querySelector("form"));

    expect(await screen.findByText("✓ Saved successfully")).toBeInTheDocument();
    expect(JSON.parse(fetchWithAuth.mock.calls[1][1].body)).toEqual({
      notify_submission_received: false,
      notify_submission_updated: false,
    });
  });

  test("keeps compose edits when switching between mounted tabs", async () => {
    fetchWithAuth.mockResolvedValueOnce(jsonResponse(preferences));
    mockSubmissionLists();
    render(<NotificationCentre />);
    await screen.findByRole("checkbox", { name: "New submission received" });

    fireEvent.click(screen.getByRole("tab", { name: "Send email" }));
    await screen.findByRole("checkbox", { name: "Select Pending Person" });
    fireEvent.change(screen.getByLabelText("Subject template"), {
      target: { value: "Unsaved subject" },
    });
    fireEvent.click(screen.getByRole("tab", { name: "Settings" }));
    fireEvent.click(screen.getByRole("tab", { name: "Send email" }));

    expect(screen.getByLabelText("Subject template")).toHaveValue(
      "Unsaved subject"
    );
  });

  test("a submission deep link opens Compose and preselects a rejected row", async () => {
    setTestLocation({
      pathname: "/admin-panel/notifications",
      search: "?submission=3",
    });
    mockSubmissionLists();

    render(<NotificationCentre />);

    const checkbox = await screen.findByRole("checkbox", {
      name: "Select Rejected Person",
    });
    await waitFor(() => expect(checkbox).toBeChecked());
    expect(screen.getByRole("tab", { name: "Send email" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(
      screen.queryByRole("tab", { name: "Settings", selected: true })
    ).not.toBeInTheDocument();
    expect(fetchWithAuth.mock.calls.map(([url]) => url)).toEqual([
      "/api/admin/submissions/?status=pending",
      "/api/admin/submissions/?status=approved",
      "/api/admin/submissions/?status=rejected",
    ]);
  });

  test("refetches an already visited History tab after sending", async () => {
    let historyFetches = 0;
    fetchWithAuth.mockImplementation(async (url) => {
      if (url === "/api/admin/notification-preferences/me/") {
        return jsonResponse(preferences);
      }
      if (url === "/api/admin/submissions/?status=pending") {
        return jsonResponse([pendingSubmission]);
      }
      if (url.startsWith("/api/admin/submissions/?status=")) {
        return jsonResponse([]);
      }
      if (url === "/api/admin/notifications/?limit=100") {
        historyFetches += 1;
        return jsonResponse(
          historyFetches === 1
            ? []
            : [
                {
                  id: 99,
                  created_at: "2026-12-20T11:00:00Z",
                  kind: "manual",
                  audience: "participant",
                  recipient: "pending@example.org",
                  subject: "New sent message",
                  status: "pending",
                  attempts: 0,
                  submission: null,
                  created_by: null,
                },
              ]
        );
      }
      if (url === "/api/admin/notifications/send/") {
        return jsonResponse({ batch_id: "b", queued: 1, created: 1 }, 202);
      }
      throw new Error(`Unexpected fetch: ${url}`);
    });
    render(<NotificationCentre />);
    await screen.findByRole("checkbox", { name: "New submission received" });

    fireEvent.click(screen.getByRole("tab", { name: "History" }));
    expect(await screen.findByText("No notifications yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Send email" }));
    await screen.findByRole("checkbox", { name: "Select Pending Person" });
    fireEvent.click(
      screen.getByRole("checkbox", { name: "Select Pending Person" })
    );
    fireEvent.change(screen.getByLabelText("Subject template"), {
      target: { value: "Hi {{ name }}" },
    });
    fireEvent.change(screen.getByLabelText("Body template"), {
      target: { value: "Body for {{ name }}" },
    });
    fireEvent.click(screen.getByRole("button", { name: "SEND EMAIL" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Record messages" })
    );
    expect(await screen.findByText("Messages recorded")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "View history" }));

    expect(await screen.findByText("New sent message")).toBeInTheDocument();
    expect(historyFetches).toBe(2);
  });

  test("an unknown submission deep link shows an inline error", async () => {
    setTestLocation({
      pathname: "/admin-panel/notifications",
      search: "?submission=999",
    });
    mockSubmissionLists();

    render(<NotificationCentre />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Submission 999 was not found"
    );
    expect(
      screen.getByRole("checkbox", { name: "Select Rejected Person" })
    ).not.toBeChecked();
  });
});
