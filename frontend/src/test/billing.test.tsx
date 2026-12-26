import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, USER, WS } from "./utils";

const plan = { id: "p1", code: "starter", name: "Starter", description: "Small teams", currency: "INR", monthly_price: "2999.00", yearly_price: "29990.00",
  included_minutes: 1000, included_ai_minutes: 1000, max_agents: 1, max_numbers: 1, max_users: 2, max_concurrent_calls: 1,
  overage_per_minute: "5.00", extra_agent_price: "500.00", trial_days: 14, is_enterprise: false, features: ["One agent"], version: 1 };

describe("billing and finance", () => {
  it("starts a paid checkout from the customer billing page", async () => {
    const auth = { "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [WS] };
    const calls = mockFetch({ ...auth,
      "GET /billing/subscription": { subscription: { id: "s1", status: "trialing", billing_cycle: "monthly", plan, trial_ends_at: null, current_period_end: null, cancel_at_period_end: false, extra_agents: 0, discount_percent: "0" },
        limits: { max_agents: 1, max_numbers: 1, max_users: 2 }, usage: { agents: 0, numbers: 0, users: 1 }, payments_enabled: true },
      "GET /billing/invoices": [], "GET /billing/payments": [], "GET /plans": [plan],
      "POST /billing/checkout": { checkout_url: "http://localhost:8000/checkout/local-token", status: "pending" } });
    renderApp("/app/billing");
    await userEvent.click(await screen.findByRole("button", { name: "Continue with this plan" }));
    await waitFor(() => expect(calls.find((call) => call.method === "POST" && call.url === "/billing/checkout")?.body)
      .toEqual({ plan_code: "starter", billing_cycle: "monthly" }));
  });

  it("lets a platform admin request a partial refund", async () => {
    const admin = { ...USER, is_super_admin: true };
    const calls = mockFetch({ "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": admin, "GET /workspaces": [],
      "GET /admin/finance": { by_currency: [{ currency: "INR", recognized_revenue: "100", actual_costs: "70", estimated_costs: "5", gross_profit: "30" }], provider_invoices: [] },
      "GET /admin/payments": [{ id: "pay1", workspace: "Acme", amount: "100.00", tax_amount: "18.00", currency: "INR", status: "captured", method: "upi", paid_at: "2026-12-01T00:00:00Z" }],
      "POST /admin/payments/pay1/refund": { status: "pending", amount: "25.00", currency: "INR" } });
    renderApp("/admin/finance");
    expect(await screen.findByRole("heading", { name: "Finance" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Refund amount for Acme"), "25");
    await userEvent.click(screen.getByRole("button", { name: "Refund" }));
    await userEvent.click(await screen.findByRole("button", { name: "Request refund" }));
    await waitFor(() => expect(calls.find((call) => call.method === "POST" && call.url === "/admin/payments/pay1/refund")?.body)
      .toEqual({ amount: "25", reason: "Platform admin refund" }));
  });
});
