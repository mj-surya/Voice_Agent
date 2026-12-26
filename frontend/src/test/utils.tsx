import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import App from "@/App";
import { AuthProvider } from "@/lib/auth";

type Handler = (url: string, init: RequestInit) => { status?: number; body?: unknown } | undefined;

/** Install a fetch mock routed by "METHOD /path". Unmatched calls return 404. */
export function mockFetch(routes: Record<string, Handler | object>) {
  const calls: { method: string; url: string; body: any; headers: Record<string, string> }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input).replace(/^\/api\/v1/, "");
    const method = (init.method ?? "GET").toUpperCase();
    calls.push({ method, url, body: init.body instanceof FormData ? init.body : init.body ? JSON.parse(String(init.body)) : undefined, headers: (init.headers ?? {}) as Record<string, string> });
    const key = Object.keys(routes).find((k) => { const [m, p] = k.split(" "); return m === method && url.split("?")[0] === p; });
    const r = key ? routes[key] : undefined;
    const isSpec = (o: any) => o && typeof o === "object" && "status" in o && "body" in o;
    const res = typeof r === "function" ? (r as Handler)(url, init) : isSpec(r) ? (r as any) : r ? { body: r } : { status: 404, body: { error: { code: "not_found", message: "Not found" } } };
    return new Response(JSON.stringify(res?.body ?? {}), { status: res?.status ?? 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return calls;
}

export function renderApp(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}><AuthProvider><App /></AuthProvider></MemoryRouter>
    </QueryClientProvider>,
  );
}

export const USER = { id: "u1", email: "asha@example.com", full_name: "Asha Owner", phone: null, is_super_admin: false, email_verified: true, created_at: "2026-12-01T00:00:00Z", deletion_requested_at: null };
export const WS = { id: "w1", name: "Acme Corp", slug: "acme", industry: null, business_email: null, contact_number: null, country: "IN", timezone: "Asia/Kolkata", website: null, description: null, status: "active", is_demo: false, created_at: "2026-12-01T00:00:00Z",
  onboarding: { steps: [], completed_steps: ["profile", "plan"], dismissed: false, completed_at: null }, role: { key: "owner", name: "Workspace Owner" },
  permissions: ["workspace.manage", "members.view", "members.manage", "billing.view", "billing.manage", "connections.manage", "numbers.view", "reports.view", "reports.manage", "audit.view", "agents.view", "agents.manage", "knowledge.manage", "calls.place", "numbers.manage", "contacts.view", "contacts.manage", "campaigns.view", "campaigns.manage", "conversations.view"] };
export const SUMMARY = { range: {}, counts: { agents: 2, active_agents: 1, numbers: 0, calls: 12, successful: 10, failed: 1, answered: 10, missed: 1, inbound: 8, outbound: 4, minutes: 33.5 },
  includes_demo_data: false, limits: { max_agents: 5, max_numbers: 3, included_minutes: 2500 }, subscription: { plan: "Growth", status: "trialing", period_end: null },
  series: [{ date: "2026-12-22", calls: 12, answered: 10, failed: 2, inbound: 8, outbound: 4, minutes: 33.5 }], recent_conversations: [], upcoming_campaigns: [], recent_activity: [], alerts: [] };
