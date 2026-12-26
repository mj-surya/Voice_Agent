import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, USER, WS } from "./utils";

const auth = { "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [WS] };

describe("CRM, campaigns and reports", () => {
  it("creates a contact from the customer app", async () => {
    const calls = mockFetch({ ...auth, "GET /contacts": { items: [], total: 0 }, "POST /contacts": { id: "c1", phone_e164: "+919876543210" } });
    renderApp("/app/contacts");
    await userEvent.click(await screen.findByRole("button", { name: "Add contact" }));
    await userEvent.type(screen.getByPlaceholderText("+91 98765 43210"), "+91 98765 43210");
    await userEvent.click(screen.getByRole("button", { name: "Add contact" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/contacts")?.body).toMatchObject({ phone_e164: "+91 98765 43210", status: "new" }));
  });

  it("resumes a paused campaign", async () => {
    const campaign = { id: "ca1", name: "Spring follow-up", status: "paused", timezone: "Asia/Kolkata", window_start: "09:00", window_end: "18:00",
      max_concurrency: 1, total: 2, progress: { queued: 2, retry: 0, in_progress: 0, completed: 0, failed: 0, skipped: 0 } };
    const calls = mockFetch({ ...auth, "GET /campaigns": [campaign], "POST /campaigns/ca1/resume": { ...campaign, status: "running" } });
    renderApp("/app/campaigns");
    await userEvent.click(await screen.findByRole("button", { name: /Resume/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/campaigns/ca1/resume")).toBe(true));
  });

  it("loads analytics and saves opt-in email settings", async () => {
    const settings = { recipients: [], enabled: false, per_call: false, daily: true, weekly: false, agents: [{ id: "a1", name: "Reception", send_email_report: false }] };
    const calls = mockFetch({ ...auth, "GET /reports/settings": settings, "GET /reports/analytics": { calls: 4, completed: 3, failed: 1, minutes: 6.5,
      conversions: 1, answer_rate: 0.75, conversion_rate: 0.33, outcomes: { successful: 1 }, agents: [{ agent_id: "a1", agent_name: "Reception", calls: 4, completed: 3, failed: 1, minutes: 6.5, converted: 1 }] },
      "PUT /reports/settings": { ...settings, enabled: true, recipients: ["team@example.com"] } });
    renderApp("/app/reports");
    expect((await screen.findAllByText("6.5")).length).toBeGreaterThanOrEqual(1);
    await userEvent.click(screen.getByLabelText("Enable email reports"));
    await userEvent.type(screen.getByPlaceholderText("team@example.com"), "team@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT" && c.url === "/reports/settings")?.body).toMatchObject({ enabled: true, recipients: ["team@example.com"] }));
  });
});
