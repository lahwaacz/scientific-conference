import { StrictMode } from "react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { fetchWithAuth } from "../../utils/api";
import NotificationHistory from "./NotificationHistory";

vi.mock("../../utils/api", async () => ({
  ...(await vi.importActual("../../utils/api")),
  fetchWithAuth: vi.fn(),
}));

const pendingNotification = {
  id: 10,
  created_at: "2026-12-20T10:00:00Z",
  kind: "manual",
  audience: "participant",
  recipient: "person@example.org",
  subject: "Personal message",
  status: "pending",
  attempts: 0,
  sent_at: null,
  submission: { id: 1, reference: "wsc-0001" },
  created_by: { id: 7, username: "manager" },
};
const failedNotification = {
  ...pendingNotification,
  id: 11,
  subject: "Failed message",
  status: "failed",
  attempts: 3,
};
const sentNotification = {
  ...pendingNotification,
  id: 12,
  subject: "Delivered message",
  status: "sent",
  attempts: 1,
};

function jsonResponse(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  };
}

async function renderHistory(items = [pendingNotification]) {
  fetchWithAuth.mockResolvedValueOnce(jsonResponse(items));
  render(<NotificationHistory />);
  if (items.length > 0) {
    await screen.findByText(items[0].subject);
  } else {
    await screen.findByText("No notifications yet");
  }
}

describe("NotificationHistory", () => {
  beforeEach(() => {
    fetchWithAuth.mockReset();
  });

  test("loads a body-free capped list and only offers resend for pending/failed", async () => {
    await renderHistory([
      { ...pendingNotification, body: "LIST BODY MUST NOT BE SHOWN" },
      failedNotification,
      sentNotification,
    ]);

    expect(fetchWithAuth).toHaveBeenCalledWith(
      "/api/admin/notifications/?limit=100"
    );
    expect(
      screen.queryByText("LIST BODY MUST NOT BE SHOWN")
    ).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Details" })).toHaveLength(3);
    expect(screen.getAllByRole("button", { name: "Resend" })).toHaveLength(2);
    expect(screen.getAllByText("wsc-0001")).toHaveLength(3);
    expect(screen.getAllByText("manager")).toHaveLength(3);
    expect(screen.getByText(/capped at 100/)).toBeInTheDocument();
  });

  test("applies kind and status filters while preserving the fixed limit", async () => {
    await renderHistory([]);
    fetchWithAuth.mockResolvedValueOnce(jsonResponse([]));
    fireEvent.change(screen.getByLabelText("Kind"), {
      target: { value: "manual" },
    });
    await waitFor(() => expect(fetchWithAuth).toHaveBeenCalledTimes(2));
    let url = new URL(fetchWithAuth.mock.calls[1][0], "http://component.test");
    expect(url.pathname).toBe("/api/admin/notifications/");
    expect(Object.fromEntries(url.searchParams)).toEqual({
      limit: "100",
      kind: "manual",
    });

    fetchWithAuth.mockResolvedValueOnce(jsonResponse([]));
    fireEvent.change(screen.getByLabelText("Status"), {
      target: { value: "failed" },
    });
    await waitFor(() => expect(fetchWithAuth).toHaveBeenCalledTimes(3));
    url = new URL(fetchWithAuth.mock.calls[2][0], "http://component.test");
    expect(Object.fromEntries(url.searchParams)).toEqual({
      limit: "100",
      kind: "manual",
      status: "failed",
    });
  });

  test("shows a loading state and then the empty state", async () => {
    let resolveList;
    fetchWithAuth.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveList = resolve;
        })
    );
    render(<NotificationHistory />);
    expect(
      screen.getByRole("status", { name: "Loading notification history" })
    ).toBeInTheDocument();

    await act(async () => {
      resolveList(jsonResponse([]));
    });
    expect(await screen.findByText("No notifications yet")).toBeInTheDocument();
  });

  test("finishes loading after React StrictMode effect replay", async () => {
    fetchWithAuth.mockResolvedValue(jsonResponse([pendingNotification]));
    render(
      <StrictMode>
        <NotificationHistory />
      </StrictMode>
    );

    expect(await screen.findByText("Personal message")).toBeInTheDocument();
    expect(
      screen.queryByRole("status", { name: "Loading notification history" })
    ).not.toBeInTheDocument();
    expect(fetchWithAuth.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  test("refetches when it becomes active again after a send", async () => {
    fetchWithAuth.mockResolvedValueOnce(jsonResponse([pendingNotification]));
    const { rerender } = render(<NotificationHistory active />);
    await screen.findByText("Personal message");

    rerender(<NotificationHistory active={false} />);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse([
        { ...pendingNotification, id: 13, subject: "New sent message" },
      ])
    );
    rerender(<NotificationHistory active />);

    await waitFor(() => expect(fetchWithAuth).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("New sent message")).toBeInTheDocument();
  });

  test("renders formatted list errors", async () => {
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ kind: ["Invalid notification kind."] }, 400)
    );
    render(<NotificationHistory />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "kind: Invalid notification kind."
    );
  });

  test("detail renders the body and last error as plain text", async () => {
    await renderHistory();
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({
        ...pendingNotification,
        body: "<strong>not markup</strong>\n{{ tracking_link }}",
        last_error: "SMTP connection failed",
      })
    );

    fireEvent.click(screen.getByText("Personal message").closest("tr"));

    const body = await screen.findByTestId("notification-body");
    expect(
      screen.getByRole("dialog", { name: "Notification details" })
    ).toBeInTheDocument();
    expect(fetchWithAuth).toHaveBeenCalledWith("/api/admin/notifications/10/");
    expect(body).toHaveTextContent("<strong>not markup</strong>");
    expect(body.querySelector("strong")).toBeNull();
    expect(screen.getByTestId("notification-last-error")).toHaveTextContent(
      "SMTP connection failed"
    );
    const detail = screen.getByTestId("notification-detail-content");
    expect(within(detail).getByText("manager")).toBeInTheDocument();
    expect(within(detail).getByText("wsc-0001")).toBeInTheDocument();
  });

  test("detail errors are shown inside the modal", async () => {
    await renderHistory();
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ non_field_errors: ["Not found."] }, 404)
    );
    fireEvent.click(screen.getByRole("button", { name: "Details" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Not found.");
    expect(screen.queryByTestId("notification-body")).not.toBeInTheDocument();
  });

  test("resend posts and refetches both the list and an open detail", async () => {
    await renderHistory();
    fetchWithAuth.mockResolvedValueOnce(jsonResponse(pendingNotification));
    fireEvent.click(screen.getByRole("button", { name: "Details" }));
    const detail = await screen.findByTestId("notification-detail-content");
    fireEvent.click(within(detail).getByRole("button", { name: "Resend" }));

    fetchWithAuth
      .mockResolvedValueOnce(jsonResponse(pendingNotification))
      .mockResolvedValueOnce(
        jsonResponse([{ ...pendingNotification, status: "retrying" }])
      )
      .mockResolvedValueOnce(
        jsonResponse({ ...pendingNotification, status: "retrying" })
      );
    fireEvent.click(screen.getByRole("button", { name: "Requeue" }));

    expect(
      await screen.findByText("Notification requeued")
    ).toBeInTheDocument();
    await waitFor(() => expect(fetchWithAuth).toHaveBeenCalledTimes(5));
    expect(fetchWithAuth.mock.calls[2]).toEqual([
      "/api/admin/notifications/10/resend/",
      { method: "POST" },
    ]);
    expect(fetchWithAuth.mock.calls[3][0]).toBe(
      "/api/admin/notifications/?limit=100"
    );
    expect(fetchWithAuth.mock.calls[4][0]).toBe("/api/admin/notifications/10/");
    await waitFor(() =>
      expect(
        within(screen.getByTestId("notification-detail-content")).getByText(
          "Retrying"
        )
      ).toBeInTheDocument()
    );
  });

  test("disables and single-flights the confirmation while resending", async () => {
    await renderHistory();
    fireEvent.click(screen.getByRole("button", { name: "Resend" }));
    let resolveResend;
    fetchWithAuth.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveResend = resolve;
        })
    );
    fetchWithAuth.mockResolvedValueOnce(jsonResponse([pendingNotification]));

    fireEvent.click(screen.getByRole("button", { name: "Requeue" }));
    const pendingButton = screen.getByRole("button", { name: "Requeueing..." });
    expect(pendingButton).toBeDisabled();
    fireEvent.click(pendingButton);
    expect(fetchWithAuth).toHaveBeenCalledTimes(2);

    await act(async () => {
      resolveResend(jsonResponse(pendingNotification));
    });
    expect(
      await screen.findByText("Notification requeued")
    ).toBeInTheDocument();
    expect(fetchWithAuth).toHaveBeenCalledTimes(3);
  });

  test.each([409, 404])(
    "shows a %i resend error without refreshing",
    async (statusCode) => {
      await renderHistory([failedNotification]);
      fireEvent.click(screen.getByRole("button", { name: "Resend" }));
      fetchWithAuth.mockResolvedValueOnce(
        jsonResponse(
          { non_field_errors: [`Resend rejected with ${statusCode}.`] },
          statusCode
        )
      );
      fireEvent.click(screen.getByRole("button", { name: "Requeue" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        `Resend rejected with ${statusCode}.`
      );
      expect(fetchWithAuth).toHaveBeenCalledTimes(2);
      expect(screen.getByText("Requeue notification?")).toBeInTheDocument();
    }
  );
});
