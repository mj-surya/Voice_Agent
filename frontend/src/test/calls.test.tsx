import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, USER, WS } from "./utils";

const authed = { "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [{ ...WS, limits: { max_numbers: 3 } }] };
const AGENT = { id: "a1", name: "Front desk", status: "active", voice: null, current_version: 1, sync_status: "synced", knowledge_base_ids: [] };
const NUM = { id: "n1", number: "+918047112233", label: "Main line", country: "IN", status: "inactive", routing_status: "ready", routing_error: null,
  last_synced_at: null, agent: null, direction: null, can_inbound: true, can_outbound: true, created_at: "" };

describe("Phone numbers", () => {
  it("explains when the current plan does not include phone numbers", async () => {
    mockFetch({ ...authed, "GET /workspaces": [{ ...WS, limits: { max_numbers: 0 } }],
      "GET /numbers": { items: [], routing: { phone_system_connected: true, flow_configured: true } } });
    renderApp("/app/numbers");
    expect(await screen.findByText("Your current plan doesn’t include phone numbers")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Usage & billing" }).at(-1)).toHaveAttribute("href", "/app/billing");
    expect(screen.getByRole("button", { name: /Buy phone number/ })).toBeDisabled();
  });

  it("searches and purchases an available number in Auralink", async () => {
    let items: any[] = [];
    const calls = mockFetch({ ...authed, "GET /agents": [AGENT],
      "GET /numbers": () => ({ body: { items, routing: { phone_system_connected: true, flow_configured: true } } }),
      "GET /numbers/available": [{ number: "+918047112233", label: "Main line", region: "KA", country: "IN", number_type: "Landline",
        voice: true, one_time_price: "0", rental_price: "500", currency: "INR" }],
      "POST /numbers/purchase": () => { items = [NUM]; return { status: 201, body: NUM }; } });
    renderApp("/app/numbers");
    await userEvent.click(await screen.findByRole("button", { name: /Buy phone number/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: /Search numbers/ }));
    expect(await within(dialog).findByText(/Main line/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Buy" }));
    await userEvent.click(await screen.findByRole("button", { name: /Purchase number/ }));
    await waitFor(() => expect(calls.find((c) => c.url === "/numbers/purchase")?.body).toMatchObject({
      number: "+918047112233", country: "IN", number_type: "Landline", region: null,
    }));
    expect(await screen.findByText("Main line")).toBeInTheDocument();
  });

  it("assigns an active agent to a purchased number with managed routing", async () => {
    let num: any = NUM;
    const calls = mockFetch({ ...authed, "GET /agents": [AGENT], "GET /numbers": () => ({ body: { items: [num], routing: { phone_system_connected: true, flow_configured: true } } }),
      "PUT /numbers/n1/agent": () => { num = { ...NUM, status: "active", agent: { id: "a1", name: "Front desk", status: "active" } }; return { body: num }; } });
    renderApp("/app/numbers");
    await screen.findByRole("option", { name: "Front desk" });
    await userEvent.selectOptions(screen.getByLabelText("Agent for +918047112233"), "a1");
    await waitFor(() => expect(calls.find((c) => c.url === "/numbers/n1/agent")?.body).toEqual({ agent_id: "a1", direction: "both" }));
    expect(await screen.findByText("Live")).toBeInTheDocument();
  });

  it("places a test call from a live number", async () => {
    const live = { ...NUM, status: "active", agent: { id: "a1", name: "Front desk", status: "active" } };
    const calls = mockFetch({ ...authed, "GET /agents": [AGENT], "GET /numbers": { items: [live], routing: { phone_system_connected: true, flow_configured: true } },
      "POST /calls/test": { status: 201, body: { call_id: "c1", conversation_id: "v1", status: "queued", message: "Calling now." } } });
    renderApp("/app/numbers");
    await userEvent.click(await screen.findByRole("button", { name: /Test call/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /Call now/ })).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Number to call"), "+91 98765 43210");
    await userEvent.click(within(dialog).getByRole("button", { name: /Call now/ }));
    await waitFor(() => expect(calls.find((c) => c.url === "/calls/test")?.body).toEqual({ number_id: "n1", agent_id: "a1", to_number: "+91 98765 43210" }));
    expect(await within(dialog).findByText("Call started")).toBeInTheDocument();
  });

  it("lets a user choose an agent and caller number for a phone test from Agent Studio", async () => {
    const live = { ...NUM, status: "inactive", agent: null };
    const draftAgent = { ...AGENT, status: "draft" };
    const calls = mockFetch({ ...authed, "GET /agents": [draftAgent], "GET /agents/options": { languages: [], model_tiers: [], engine_ready: true },
      "GET /agents/templates": [], "GET /numbers": { items: [live], routing: { phone_system_connected: true, flow_configured: true } },
      "POST /calls/test": { status: 201, body: { call_id: "c2", status: "queued", message: "Calling now." } } });
    renderApp("/app/agents");
    await userEvent.click(await screen.findByRole("button", { name: /Phone test call/ }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dialog).getByLabelText("Agent"), "a1");
    await userEvent.type(within(dialog).getByLabelText("Number to call"), "+91 98765 43210");
    await userEvent.click(within(dialog).getByRole("button", { name: /Call now/ }));
    await waitFor(() => expect(calls.find((call) => call.url === "/calls/test")?.body).toEqual({
      number_id: "n1", agent_id: "a1", to_number: "+91 98765 43210",
    }));
  });

  it("uses the Exotel trial caller ID when no purchased number is ready", async () => {
    const draftAgent = { ...AGENT, status: "draft" };
    const calls = mockFetch({ ...authed, "GET /agents": [draftAgent], "GET /agents/options": { languages: [], model_tiers: [], engine_ready: true },
      "GET /agents/templates": [], "GET /numbers": { items: [], test_call_source: { id: "trial_default", number: "+919513886363", label: "Trial caller ID" },
        routing: { phone_system_connected: true, flow_configured: true } },
      "POST /calls/test": { status: 201, body: { call_id: "c3", status: "queued", message: "Calling now." } } });
    renderApp("/app/agents");
    await userEvent.click(await screen.findByRole("button", { name: /Phone test call/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("option", { name: /Trial caller ID.*919513886363/ })).toBeInTheDocument();
    expect(within(dialog).getByText(/Trial calls use the shared trial caller ID/)).toBeInTheDocument();
    await userEvent.selectOptions(within(dialog).getByLabelText("Agent"), "a1");
    expect(within(dialog).getByText(/A usable voice from your library will be assigned automatically/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText("Number to call"), "+91 98765 43210");
    await userEvent.click(within(dialog).getByRole("button", { name: /Call now/ }));
    await waitFor(() => expect(calls.find((call) => call.url === "/calls/test")?.body).toEqual({
      number_id: "trial_default", agent_id: "a1", to_number: "+91 98765 43210",
    }));
  });
});

describe("Conversations", () => {
  const ROW = { id: "v1", agent: { id: "a1", name: "Front desk" }, channel: "phone", direction: "inbound", from_number: "+919811122233", to_number: "+918047112233",
    call_status: "completed", status: "completed", outcome: "successful", started_at: "2026-12-22T10:00:00Z", duration_seconds: 95, is_demo: false,
    summary: "Caller booked a cleaning.", sentiment: "positive", follow_up_required: false, purpose: "inbound" };

  it("lists, filters and opens a conversation", async () => {
    const calls = mockFetch({ ...authed, "GET /agents": [AGENT], "GET /conversations": { items: [ROW], total: 1, page: 1, page_size: 25 },
      "GET /conversations/v1": { ...ROW, transcript: [{ role: "agent", message: "Hello, Acme Dental.", time: 0 }, { role: "user", message: "I need a cleaning", time: 3 }],
        collected_data: { preferred_date: "Friday" }, evaluation: {}, intent: "booking", failure_reason: null, business_number: "+918047112233", has_recording: true } });
    const { container } = renderApp("/app/conversations");
    expect(await screen.findByText("Caller booked a cleaning.")).toBeInTheDocument();
    expect(screen.getByText("1m 35s")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Direction"), "inbound");
    await waitFor(() => expect(calls.some((c) => c.url.includes("direction=inbound"))).toBe(true));
    await userEvent.click(screen.getByRole("link", { name: /2026|Dec/ }));
    expect(await screen.findByText("I need a cleaning")).toBeInTheDocument();
    expect(screen.getByText("Friday")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Load recording/ })).toBeInTheDocument();
    expect(container.innerHTML.toLowerCase()).not.toMatch(/elevenlabs|exotel/);
  });
});
