import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, SUMMARY, USER, WS } from "./utils";

const authed = { "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [WS] };

describe("customer app", () => {
  it("renders dashboard metrics from the API", async () => {
    mockFetch({ ...authed, "GET /dashboard/summary": SUMMARY });
    renderApp("/app");
    expect(await screen.findByText("Total calls")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("Finish setting up Auralink")).toBeInTheDocument();
  });

  it("navigates to the working campaigns page", async () => {
    mockFetch({ ...authed, "GET /dashboard/summary": SUMMARY, "GET /campaigns": [] });
    renderApp("/app");
    const nav = await screen.findAllByRole("link", { name: /Call campaigns/ });
    await userEvent.click(nav[0]);
    expect(await screen.findByRole("heading", { name: "Call campaigns" })).toBeInTheDocument();
    expect(await screen.findByText("No campaigns yet")).toBeInTheDocument();
  });

  it("shows the platform-managed phone service without customer credentials", async () => {
    const account = { id: "t1", display_name: "Auralink phone service", region: "India", status: "verified", status_message: null,
      number_count: null, last_checked_at: "2026-12-26T10:00:00Z", connected_at: "", managed_by_platform: true,
      checks: [{ key: "credentials", label: "Phone service connection", status: "pass", message: "" },
        { key: "voicebot", label: "AI calling", status: "pass", message: "Platform call flow is configured." }] };
    const calls = mockFetch({ ...authed, "GET /connections/phone-system": { account, platform_configured: true },
      "POST /connections/phone-system/recheck": { account, platform_configured: true } });
    renderApp("/app/connections");
    expect(await screen.findByText("Auralink phone service")).toBeInTheDocument();
    expect(screen.getByText("Phone service connection")).toBeInTheDocument();
    expect(screen.queryByLabelText("API key")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Re-check service/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/connections/phone-system/recheck")).toBe(true));
  });

  it("explains when platform phone service is not ready", async () => {
    mockFetch({ ...authed, "GET /connections/phone-system": { account: null, platform_configured: false } });
    renderApp("/app/connections");
    expect(await screen.findByText("Phone service is unavailable")).toBeInTheDocument();
  });

  it("billing page shows the plan, usage and invoices state", async () => {
    mockFetch({ ...authed, "GET /billing/subscription": { subscription: null, limits: { max_agents: 1, max_numbers: 0, max_users: 1 }, usage: { agents: 0, numbers: 0, users: 1 }, payments_enabled: false },
      "GET /billing/invoices": [], "GET /plans": [{ code: "starter", name: "Starter", description: "", monthly_price: "2999.00", yearly_price: "29990.00", trial_days: 14, features: ["1 AI agent"] }] });
    renderApp("/app/billing");
    expect(await screen.findByText("Online payment isn't open yet")).toBeInTheDocument();
    expect(await screen.findByText("No invoices yet")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Start free trial" })).toBeInTheDocument();
  });
});

describe("admin console", () => {
  const admin = { ...USER, is_super_admin: true };
  const overview = { customers: { total: 3, active: 2, suspended: 1 }, subscriptions: { total: 2, active: 1, trialing: 1, cancelled: 0, past_due: 0 },
    finance: { currency: "INR", mrr: "9999.00", arr: "119988.00", recognized_revenue: "9000.00", actual_costs: "2000.00", estimated_costs: "999.00", gross_profit: "7000.00", has_cost_data: true },
    usage: { calls: 40, failed_calls: 2, minutes: 90, active_campaigns: 0 }, webhooks: { dead: 0, failed: 0 }, includes_demo: false };

  it("shows overview with profit from actual costs and estimates separated", async () => {
    mockFetch({ "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": admin, "GET /workspaces": [], "GET /admin/overview": overview });
    renderApp("/admin");
    expect(await screen.findByText("Platform overview")).toBeInTheDocument();
    const card = screen.getByText("Financial position").closest("div.rounded-2xl") as HTMLElement;
    expect(within(card).getByText("Estimated costs (not in profit)")).toBeInTheDocument();
    expect(within(card).getByText("77.8%")).toBeInTheDocument();
  });

  it("validates the plan editor", async () => {
    mockFetch({ "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": admin, "GET /workspaces": [], "GET /admin/plans": [] });
    renderApp("/admin/plans");
    await userEvent.click(await screen.findByRole("button", { name: /New plan/ }));
    await userEvent.type(screen.getByLabelText("Code"), "Bad Code");
    await userEvent.clear(screen.getByLabelText("Monthly price"));
    await userEvent.type(screen.getByLabelText("Monthly price"), "abc");
    await userEvent.click(screen.getByRole("button", { name: "Save plan" }));
    expect(await screen.findByText("Lowercase letters, numbers, - or _")).toBeInTheDocument();
    expect(screen.getByText("Enter an amount like 2999 or 2999.00")).toBeInTheDocument();
  });
});
