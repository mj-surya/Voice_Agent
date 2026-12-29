import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { mockFetch, renderApp, USER, WS } from "./utils";

const authed = { "POST /auth/refresh": { access_token: "tok" }, "GET /auth/me": USER, "GET /workspaces": [{ ...WS, limits: { max_agents: 5 } }] };
const OPTS = { languages: [{ code: "en", name: "English" }, { code: "hi", name: "Hindi" }], model_tiers: [{ key: "balanced", name: "Balanced", description: "" }], engine_ready: true };
const TEMPLATES = [{ key: "customer_support", name: "Customer support", icon: "headset", category: "Support", purpose: "Answer customer questions", first_message: "Hello", personality: "", speaking_style: "", system_prompt: "x", data_collection: [] }];
const VOICE = { id: "v1", name: "Ananya", language: "en", gender: "female", accent: "indian", description: null, category: "premade", is_cloned: false, has_preview: true, is_available: true };
const SETTINGS = { personality: "", speaking_style: "", business_context: "", instructions: "", data_collection: [], model_tier: "balanced", temperature: 0.3, max_duration_seconds: 600, turn_timeout: 7, silence_end_call_timeout: -1, stability: 0.5, similarity_boost: 0.8, speed: 1, end_call_phrases: "", fallback_message: "" };
const AGENT = { id: "a1", name: "Front desk", description: null, purpose: "Answer calls", template_key: "receptionist", language: "en", supported_languages: ["en"], language_voices: { en: "v1" }, status: "draft", voice: VOICE, current_version: 1,
  sync_status: "synced", sync_error: null, last_synced_at: null, created_at: "2026-12-20T00:00:00Z", updated_at: "2026-12-20T00:00:00Z", knowledge_base_ids: [],
  first_message: "Hi!", system_prompt: "You are the receptionist for Acme.", settings: SETTINGS, activation_problems: [] };

describe("Agent Studio", () => {
  it("shows the template gallery when empty and creates from a template", async () => {
    let created = false;
    const calls = mockFetch({ ...authed, "GET /agents": () => ({ body: created ? [AGENT] : [] }), "GET /agents/options": OPTS, "GET /agents/templates": TEMPLATES,
      "POST /agents": () => { created = true; return { status: 201, body: AGENT }; }, "GET /agents/a1": AGENT });
    renderApp("/app/agents");
    expect(await screen.findByText("Create your first AI agent")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: /Customer support/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/agents" && c.body.template_key === "customer_support")).toBe(true));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Front desk" })).toBeInTheDocument(), { timeout: 4000 });
  });

  it("edits an agent and saves a new version with the full payload", async () => {
    let saved: any = null;
    const calls = mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /agents/a1": () => ({ body: saved ?? AGENT }),
      "PUT /agents/a1": (_u, init) => { const b = JSON.parse(String(init.body)); saved = { ...AGENT, ...b, voice: VOICE, current_version: 2 }; return { body: saved }; } });
    renderApp("/app/agents/a1");
    const name = await screen.findByLabelText("Agent name");
    expect(screen.getByRole("button", { name: /Save changes/ })).toBeDisabled();
    await userEvent.clear(name);
    await userEvent.type(name, "Reception");
    expect(await screen.findByText("You have unsaved changes.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Save changes/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ name: "Reception", voice_id: "v1", settings: { turn_timeout: 7 } }));
  });

  it("supports several languages and selects a voice for each one", async () => {
    const hindiVoice = { ...VOICE, id: "v2", name: "Raj", language: "hi", gender: "male" };
    let saved: any = null;
    const calls = mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /agents/a1": () => ({ body: saved ?? AGENT }),
      "GET /voices": { items: [VOICE, hindiVoice], total: 2, page: 1, page_size: 100, facets: { languages: ["en", "hi"] } },
      "PUT /agents/a1": (_u, init) => { const body = JSON.parse(String(init.body)); saved = { ...AGENT, ...body, voice: VOICE, current_version: 2 }; return { body: saved }; } });
    renderApp("/app/agents/a1");
    await screen.findByLabelText("Default language");
    await userEvent.click(screen.getByRole("checkbox", { name: "Hindi" }));
    await userEvent.click(screen.getByRole("button", { name: "Voice" }));
    await userEvent.selectOptions(await screen.findByLabelText("Hindi"), "v2");
    await userEvent.click(screen.getByRole("button", { name: /Save changes/ }));
    await waitFor(() => expect(calls.find((call) => call.method === "PUT")?.body).toMatchObject({
      language: "en", supported_languages: ["en", "hi"], language_voices: { en: "v1", hi: "v2" },
    }));
  });

  it("lets non-default languages inherit the default voice", async () => {
    const multilingual = { ...AGENT, supported_languages: ["en", "hi"], language_voices: { en: "v1" } };
    mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /agents/a1": multilingual,
      "GET /voices": (url) => ({ body: { items: url.includes("language=hi") ? [] : [VOICE], total: url.includes("language=hi") ? 0 : 1, page: 1, page_size: 100, facets: { languages: ["en", "hi"] } } }) });
    renderApp("/app/agents/a1?tab=voice");
    expect(await screen.findByLabelText("Hindi")).toHaveValue("");
    expect(screen.getByRole("option", { name: "Use default voice" })).toBeInTheDocument();
    expect(screen.getByText("Optional override. Leave empty to use the default voice.")).toBeInTheDocument();
    expect(screen.getByText("Speaking speed is controlled by the multilingual voice model.")).toBeInTheDocument();
  });

  it("keeps voices blocked by the connected provider plan out of agent selection", async () => {
    const blocked = { ...VOICE, id: "v-blocked", name: "Plan restricted voice", is_usable: false };
    mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /agents/a1": AGENT,
      "GET /voices": { items: [VOICE, blocked], total: 2, page: 1, page_size: 100, facets: { languages: ["en"] } } });
    renderApp("/app/agents/a1?tab=voice");
    const blockedOption = await screen.findByRole("option", { name: /Plan restricted voice.*unavailable on connected voice plan/ });
    expect(blockedOption).toBeDisabled();
  });

  it("blocks activation and lists the problems", async () => {
    mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /agents/a1": { ...AGENT, activation_problems: ["Choose a voice."] } });
    renderApp("/app/agents/a1");
    expect(await screen.findByText("Choose a voice.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Activate/ })).toBeDisabled();
  });

  it("lets a user place a phone test call from the selected agent", async () => {
    const draftAgent = { ...AGENT, status: "draft" };
    const liveNumber = { id: "n1", number: "+918047112233", label: "Main line", country: "IN", status: "inactive",
      routing_status: "ready", routing_error: null, last_synced_at: null, agent: null, direction: "both",
      can_inbound: true, can_outbound: true, created_at: "" };
    const calls = mockFetch({ ...authed, "GET /agents": [draftAgent], "GET /agents/options": OPTS,
      "GET /agents/a1": draftAgent, "GET /numbers": { items: [liveNumber] },
      "POST /calls/test": { status: 201, body: { call_id: "c1", status: "queued", message: "Calling now." } } });
    renderApp("/app/agents/a1");
    await userEvent.click(await screen.findByRole("button", { name: /Phone test call/ }));
    await userEvent.type(await screen.findByLabelText("Number to call"), "+91 98765 43210");
    await userEvent.click(screen.getByRole("button", { name: /Call now/ }));
    await waitFor(() => expect(calls.find((call) => call.url === "/calls/test")?.body).toEqual({
      number_id: "n1", agent_id: "a1", to_number: "+91 98765 43210",
    }));
  });

  it("warns honestly when the voice engine is not enabled", async () => {
    mockFetch({ ...authed, "GET /agents": [], "GET /agents/options": { ...OPTS, engine_ready: false }, "GET /agents/templates": TEMPLATES });
    renderApp("/app/agents");
    expect(await screen.findByText("Voice engine not enabled yet")).toBeInTheDocument();
  });
});

describe("Knowledge base", () => {
  it("creates a knowledge base and adds FAQs", async () => {
    const kb = { id: "k1", name: "Clinic info", description: null, created_at: "", documents: [], counts: { ready: 0, processing: 0, pending: 0, failed: 0 }, agents: [] };
    let kbs: any[] = [];
    const calls = mockFetch({ ...authed, "GET /agents/options": OPTS, "GET /knowledge-bases": () => ({ body: kbs }),
      "POST /knowledge-bases": () => { kbs = [kb]; return { status: 201, body: kb }; },
      "POST /knowledge-bases/k1/documents/faq": { status: 201, body: {} } });
    renderApp("/app/knowledge");
    await userEvent.click((await screen.findAllByRole("button", { name: /knowledge base/i }))[0]);
    await userEvent.type(await screen.findByLabelText("Name"), "Clinic info");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));
    await userEvent.click(await screen.findByRole("button", { name: /Add FAQs/ }));
    await userEvent.type(screen.getByLabelText("Question 1"), "Are you open Sunday?");
    await userEvent.type(screen.getByLabelText("Answer 1"), "No.");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/faq"))?.body.items).toEqual([{ question: "Are you open Sunday?", answer: "No." }]));
  });
});

describe("Voice library", () => {
  it("lists voices without exposing provider details", async () => {
    mockFetch({ ...authed, "GET /voices": { items: [{ ...VOICE, used_by_agents: 2 }], total: 1, page: 1, page_size: 24, facets: { languages: ["en"], genders: ["female"] }, engine_ready: true } });
    const { container } = renderApp("/app/voices");
    expect(await screen.findByText("Ananya")).toBeInTheDocument();
    expect(screen.getByText("Used by 2 agents")).toBeInTheDocument();
    expect(container.innerHTML.toLowerCase()).not.toMatch(/elevenlabs|exotel|razorpay/);
    await userEvent.click(screen.getByRole("button", { name: /Clone a voice/ }));
    expect(screen.getByRole("button", { name: /Create voice/ })).toBeDisabled();
  });

  it("labels library voices that the connected provider plan cannot use", async () => {
    const blocked = { ...VOICE, id: "v-blocked", name: "Plan restricted voice", is_usable: false };
    mockFetch({ ...authed, "GET /voices": { items: [blocked], total: 1, page: 1, page_size: 24, facets: { languages: ["en"], genders: ["female"] }, engine_ready: true } });
    renderApp("/app/voices");
    expect(await screen.findByText("Plan restricted voice")).toBeInTheDocument();
    expect(screen.getByText(/Unavailable on the connected plan/)).toBeInTheDocument();
  });
});
