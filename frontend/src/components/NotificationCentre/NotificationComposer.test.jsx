import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { fetchWithAuth } from "../../utils/api";
import NotificationComposer, { PRESETS } from "./NotificationComposer";

vi.mock("../../utils/api", async () => ({
  ...(await vi.importActual("../../utils/api")),
  fetchWithAuth: vi.fn(),
}));

const pendingSubmission = {
  id: 1,
  name: "Pending Person",
  email: "shared@example.org",
  participant_reference: "wsc-0001",
  status: "pending",
  abstract_title: "Pending abstract",
};
const approvedSubmission = {
  id: 2,
  name: "Approved Person",
  email: "shared@example.org",
  participant_reference: "wsc-0002",
  status: "approved",
  abstract_title: "Approved abstract",
};
const rejectedSubmission = {
  id: 3,
  name: "Rejected Person",
  email: "rejected@example.org",
  participant_reference: "wsc-0003",
  status: "rejected",
  abstract_title: "Rejected abstract",
};
const blankEmailSubmission = {
  id: 4,
  name: "No Email Person",
  email: " ",
  participant_reference: "wsc-0004",
  status: "pending",
};

function jsonResponse(payload, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  };
}

async function renderComposer() {
  fetchWithAuth
    .mockResolvedValueOnce(
      jsonResponse([pendingSubmission, blankEmailSubmission])
    )
    .mockResolvedValueOnce(jsonResponse([approvedSubmission]))
    .mockResolvedValueOnce(jsonResponse([rejectedSubmission]));
  const onShowHistory = vi.fn();
  render(<NotificationComposer onShowHistory={onShowHistory} />);
  await screen.findByRole("checkbox", { name: "Select Pending Person" });
  return { onShowHistory };
}

function selectSubmission(name) {
  const checkbox = screen.getByRole("checkbox", { name: `Select ${name}` });
  fireEvent.click(checkbox);
  return checkbox;
}

function applyPreset(index = 0) {
  fireEvent.change(screen.getByLabelText("Preset"), {
    target: { value: PRESETS[index].id },
  });
}

function openConfirmation() {
  fireEvent.click(screen.getByRole("button", { name: "SEND EMAIL" }));
  return screen.findByRole("heading", {
    name: "Record messages for delivery?",
  });
}

function sendCalls() {
  return fetchWithAuth.mock.calls.filter(
    ([url]) => url === "/api/admin/notifications/send/"
  );
}

function sendPayload(callIndex = 0) {
  return JSON.parse(sendCalls()[callIndex][1].body);
}

describe("NotificationComposer recipients and templates", () => {
  beforeEach(() => {
    fetchWithAuth.mockReset();
  });

  test("loads all three statuses, filters by status/search and disables blank emails", async () => {
    await renderComposer();

    expect(fetchWithAuth.mock.calls.map(([url]) => url)).toEqual([
      "/api/admin/submissions/?status=pending",
      "/api/admin/submissions/?status=approved",
      "/api/admin/submissions/?status=rejected",
    ]);
    expect(
      screen.getByRole("checkbox", { name: "Select No Email Person" })
    ).toBeDisabled();
    expect(
      screen.getByText(/No email address — cannot be selected/)
    ).toBeVisible();

    fireEvent.change(screen.getByLabelText("Recipient status"), {
      target: { value: "rejected" },
    });
    expect(screen.queryByText("Pending Person")).not.toBeInTheDocument();
    expect(screen.queryByText("Approved Person")).not.toBeInTheDocument();
    expect(screen.getByText("Rejected Person")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Recipient status"), {
      target: { value: "" },
    });
    fireEvent.change(screen.getByLabelText("Search recipients"), {
      target: { value: "WSC-0002" },
    });
    expect(screen.getByText("Approved Person")).toBeInTheDocument();
    expect(screen.queryByText("Pending Person")).not.toBeInTheDocument();
    expect(screen.queryByText("Rejected Person")).not.toBeInTheDocument();
  });

  test("select-all-shown selects only visible rows with usable addresses", async () => {
    await renderComposer();

    fireEvent.click(screen.getByRole("checkbox", { name: "Select all shown" }));

    expect(
      screen.getByRole("checkbox", { name: "Select Pending Person" })
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Select Approved Person" })
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Select Rejected Person" })
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Select No Email Person" })
    ).not.toBeChecked();
    expect(
      screen.getByText("3 submission(s) / message(s) selected")
    ).toBeVisible();

    fireEvent.change(screen.getByLabelText("Recipient status"), {
      target: { value: "rejected" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all shown" }));
    expect(
      screen.getByText("2 submission(s) / message(s) selected")
    ).toBeVisible();
    expect(
      screen.getByRole("checkbox", { name: "Select Rejected Person" })
    ).not.toBeChecked();
  });

  test("presets overwrite edits and token buttons insert at the cursor or append", async () => {
    await renderComposer();
    applyPreset(0);
    expect(screen.getByLabelText("Subject template")).toHaveValue(
      PRESETS[0].subject
    );
    expect(screen.getByLabelText("Body template")).toHaveValue(PRESETS[0].body);

    fireEvent.change(screen.getByLabelText("Subject template"), {
      target: { value: "Custom subject" },
    });
    applyPreset(1);
    expect(screen.getByLabelText("Subject template")).toHaveValue(
      PRESETS[1].subject
    );
    expect(screen.getByLabelText("Body template")).toHaveValue(PRESETS[1].body);

    const subject = screen.getByLabelText("Subject template");
    fireEvent.change(subject, { target: { value: "Hello " } });
    subject.focus();
    subject.setSelectionRange(0, 0);
    fireEvent.click(
      screen.getByRole("button", { name: "Insert reference into subject" })
    );
    expect(subject).toHaveValue("{{ reference }}Hello ");
    expect(
      screen.queryByRole("button", {
        name: "Insert tracking_link into subject",
      })
    ).not.toBeInTheDocument();

    const body = screen.getByLabelText("Body template");
    fireEvent.change(body, { target: { value: "Body\n" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Insert tracking_link into body" })
    );
    expect(body).toHaveValue("Body\n{{ tracking_link }}");
  });

  test("previews the first selected submission as plain text", async () => {
    await renderComposer();
    selectSubmission("Approved Person");
    selectSubmission("Rejected Person");
    applyPreset(0);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({
        recipient: approvedSubmission.email,
        subject: "Rendered subject",
        body: "<strong>plain text</strong>\nsecond line",
      })
    );

    fireEvent.click(
      screen.getByRole("button", { name: "PREVIEW FIRST RECIPIENT" })
    );

    const preview = await screen.findByTestId("message-preview");
    const call = fetchWithAuth.mock.calls.at(-1);
    expect(call[0]).toBe("/api/admin/notifications/preview/");
    expect(call[1].method).toBe("POST");
    expect(JSON.parse(call[1].body)).toEqual({
      submission_id: 2,
      subject_template: PRESETS[0].subject,
      body_template: PRESETS[0].body,
    });
    expect(within(preview).getByText(/Rendered subject/)).toBeInTheDocument();
    expect(preview.querySelector("pre strong")).toBeNull();
    expect(preview.querySelector("pre")).toHaveTextContent(
      "<strong>plain text</strong>"
    );
  });

  test("ignores a stale preview response after the payload changes", async () => {
    await renderComposer();
    selectSubmission("Pending Person");
    applyPreset(0);
    let resolvePreview;
    fetchWithAuth.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolvePreview = resolve;
        })
    );

    fireEvent.click(
      screen.getByRole("button", { name: "PREVIEW FIRST RECIPIENT" })
    );
    expect(screen.getByRole("button", { name: "Rendering..." })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Subject template"), {
      target: { value: "Changed subject" },
    });
    expect(
      screen.getByRole("button", { name: "PREVIEW FIRST RECIPIENT" })
    ).toBeEnabled();

    await act(async () => {
      resolvePreview(
        jsonResponse({
          recipient: pendingSubmission.email,
          subject: "Stale subject",
          body: "Stale body",
        })
      );
    });

    expect(screen.queryByTestId("message-preview")).not.toBeInTheDocument();
  });

  test("shows preview field errors without rendering a preview", async () => {
    await renderComposer();
    selectSubmission("Rejected Person");
    applyPreset(0);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ body_template: ["Unknown placeholder."] }, 400)
    );

    fireEvent.click(
      screen.getByRole("button", { name: "PREVIEW FIRST RECIPIENT" })
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "body_template: Unknown placeholder."
    );
    expect(screen.queryByTestId("message-preview")).not.toBeInTheDocument();
    expect(
      fetchWithAuth.mock.calls.filter(
        ([url]) => url === "/api/admin/notifications/send/"
      )
    ).toHaveLength(0);
  });
});

describe("NotificationComposer sending", () => {
  beforeEach(() => {
    fetchWithAuth.mockReset();
  });

  test("confirms message counts, posts an idempotent payload and resets after 202", async () => {
    const { onShowHistory } = await renderComposer();
    selectSubmission("Pending Person");
    selectSubmission("Approved Person");
    applyPreset(0);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ batch_id: "server", queued: 2, created: 2 }, 202)
    );

    await openConfirmation();
    expect(
      screen.getByText(/2 message\(s\) for 2 selected submission\(s\)/)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Duplicate addresses receive separate/)
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));

    expect(await screen.findByText("Messages recorded")).toBeInTheDocument();
    const firstPayload = sendPayload();
    expect(firstPayload).toEqual({
      batch_id: expect.stringMatching(
        /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
      ),
      submission_ids: [1, 2],
      subject_template: PRESETS[0].subject,
      body_template: PRESETS[0].body,
    });
    expect(screen.getByText(/recorded and queued for delivery/)).toBeVisible();
    expect(screen.getByText(/2 new/)).toBeVisible();
    expect(screen.getByLabelText("Subject template")).toHaveValue("");
    expect(
      screen.getByText("0 submission(s) / message(s) selected")
    ).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Stay here" }));
    selectSubmission("Rejected Person");
    applyPreset(1);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ batch_id: "server-2", queued: 1, created: 1 }, 202)
    );
    await openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));
    await screen.findByText("Messages recorded");

    expect(sendPayload(1).batch_id).not.toBe(firstPayload.batch_id);
    expect(sendPayload(1).submission_ids).toEqual([3]);
    fireEvent.click(screen.getByRole("button", { name: "View history" }));
    expect(onShowHistory).toHaveBeenCalledTimes(1);
  });

  test("an unchanged failed request retries with the same batch id", async () => {
    await renderComposer();
    const checkbox = selectSubmission("Pending Person");
    applyPreset(0);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ submission_ids: ["Try again."] }, 400)
    );

    await openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "submission_ids: Try again."
    );
    const firstBatchId = sendPayload().batch_id;
    expect(checkbox).toBeChecked();
    expect(screen.getByLabelText("Subject template")).toHaveValue(
      PRESETS[0].subject
    );

    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ batch_id: firstBatchId, queued: 1, created: 0 }, 202)
    );
    await openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));

    expect(await screen.findByText("Messages recorded")).toBeInTheDocument();
    expect(sendPayload(1).batch_id).toBe(firstBatchId);
    expect(screen.getByText(/0 new/)).toBeVisible();
  });

  test("editing a failed payload regenerates the batch id", async () => {
    await renderComposer();
    selectSubmission("Pending Person");
    applyPreset(0);
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ non_field_errors: ["Temporary failure."] }, 500)
    );

    await openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));
    await screen.findByRole("alert");
    const firstBatchId = sendPayload().batch_id;

    fireEvent.change(screen.getByLabelText("Subject template"), {
      target: { value: "Changed subject" },
    });
    fetchWithAuth.mockResolvedValueOnce(
      jsonResponse({ batch_id: "new", queued: 1, created: 1 }, 202)
    );
    await openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Record messages" }));
    await screen.findByText("Messages recorded");

    expect(sendPayload(1).batch_id).not.toBe(firstBatchId);
    expect(sendPayload(1).subject_template).toBe("Changed subject");
  });

  test("confirmation and main controls are single-flight while recording", async () => {
    await renderComposer();
    selectSubmission("Pending Person");
    applyPreset(0);
    let resolveSend;
    fetchWithAuth.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSend = resolve;
        })
    );

    await openConfirmation();
    const confirm = screen.getByRole("button", { name: "Record messages" });
    fireEvent.click(confirm);
    fireEvent.click(confirm);

    await waitFor(() => expect(sendCalls()).toHaveLength(1));
    expect(screen.getByRole("button", { name: "RECORDING..." })).toBeDisabled();
    const presetSelect = screen.getByLabelText("Preset");
    expect(presetSelect).toBeDisabled();
    expect(
      screen.getByRole("checkbox", { name: "Select all shown" })
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Insert name into subject" })
    ).toBeDisabled();
    fireEvent.change(presetSelect, { target: { value: PRESETS[1].id } });
    expect(screen.getByLabelText("Subject template")).toHaveValue(
      PRESETS[0].subject
    );
    await act(async () => {
      resolveSend(jsonResponse({ queued: 1, created: 1 }, 202));
    });
    expect(await screen.findByText("Messages recorded")).toBeInTheDocument();
    expect(sendCalls()).toHaveLength(1);
  });
});
