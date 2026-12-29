import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BookOpen, CheckCircle2, History, PhoneOutgoing, Plus, Power, RefreshCw, RotateCcw, Save, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import { Alert, Badge, Card, CardBody, CardHeader, Field, Input, PageHeader, Select, Skeleton, statusTone, Textarea } from "@/components/ui/primitives";
import { ApiError, del, get, post, put } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AgentDetail, AgentSettings, AgentVersion, VoiceItem } from "@/lib/types";
import { cn, dateTime, relative } from "@/lib/utils";
import { syncLabel } from "./AgentList";
import { PlayButton, useAgent, useAgentOptions, useKnowledgeBases } from "./hooks";
import TestPanel from "./TestPanel";
import TestCallDialog from "../TestCallDialog";

type Draft = {
  name: string; description: string; purpose: string; language: string; voice_id: string | null;
  supported_languages: string[]; language_voices: Record<string, string>;
  first_message: string; system_prompt: string; settings: AgentSettings; knowledge_base_ids: string[];
};
const TABS = [["basics", "Basics"], ["voice", "Voice"], ["behaviour", "Behaviour"], ["knowledge", "Knowledge"], ["advanced", "Advanced"], ["test", "Test"], ["versions", "Versions"]] as const;

const toDraft = (a: AgentDetail): Draft => ({
  name: a.name, description: a.description ?? "", purpose: a.purpose ?? "", language: a.language, voice_id: a.voice?.id ?? null,
  supported_languages: a.supported_languages?.length ? a.supported_languages : [a.language],
  language_voices: a.language_voices ?? (a.voice ? { [a.language]: a.voice.id } : {}),
  first_message: a.first_message ?? "", system_prompt: a.system_prompt ?? "", settings: a.settings, knowledge_base_ids: a.knowledge_base_ids,
});

function Slider({ id, label, hint, value, min, max, step, onChange, format = (v: number) => String(v) }: {
  id: string; label: string; hint?: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void; format?: (v: number) => string;
}) {
  return (
    <Field label={`${label}: ${format(value)}`} htmlFor={id} hint={hint}>
      <input id={id} type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full accent-brand-600" />
    </Field>
  );
}

export default function AgentEditor() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { can } = useAuth();
  const manage = can("agents.manage");
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") ?? "basics") as (typeof TABS)[number][0];
  const { data: agent, isLoading, error } = useAgent(id);
  const { data: opts } = useAgentOptions();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState("");
  const [phoneTestOpen, setPhoneTestOpen] = useState(false);

  useEffect(() => { if (agent) setDraft(toDraft(agent)); }, [agent]);
  const dirty = useMemo(() => !!agent && !!draft && JSON.stringify(toDraft(agent)) !== JSON.stringify(draft), [agent, draft]);
  useEffect(() => {
    const h = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  if (isLoading || (!draft && !error)) return <div className="space-y-4"><Skeleton className="h-10 w-64" /><Skeleton className="h-96" /></div>;
  if (error || !agent || !draft) return <Alert tone="error" title="Agent not found">It may have been deleted. <Link to="/app/agents" className="underline">Back to agents</Link></Alert>;

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setDraft((d) => d && { ...d, [k]: v });
  const setS = <K extends keyof AgentSettings>(k: K, v: AgentSettings[K]) => setDraft((d) => d && { ...d, settings: { ...d.settings, [k]: v } });
  const refresh = (a: AgentDetail) => { qc.setQueryData(["agent", a.id], a); qc.invalidateQueries({ queryKey: ["agents"] }); qc.invalidateQueries({ queryKey: ["agent-versions", a.id] }); };

  const save = async () => {
    setSaving(true); setErrors({});
    try {
      const a = await put<AgentDetail>(`/agents/${agent.id}`, { ...draft, voice_id: draft.voice_id || null, version_note: note || null });
      refresh(a); setNote("");
      if (a.sync_status === "synced") toast.success(`Saved as version ${a.current_version} and published.`);
      else toast.warning(`Saved as version ${a.current_version}. ${a.sync_error ?? "Not published yet."}`);
    } catch (e) {
      if (e instanceof ApiError) { setErrors(e.fields); toast.error(e.message); } else toast.error("Couldn't save.");
    } finally { setSaving(false); }
  };
  const action = async (path: string, ok: string) => {
    try { refresh(await post<AgentDetail>(`/agents/${agent.id}/${path}`)); toast.success(ok); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Something went wrong."); }
  };
  const ro = !manage;

  return (
    <div className="space-y-5">
      <Link to="/app/agents" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" />All agents</Link>
      <PageHeader title={agent.name} description={agent.purpose ?? undefined}
        badge={<span className="flex gap-1.5"><Badge tone={statusTone(agent.status)}>{agent.status}</Badge><Badge>v{agent.current_version}</Badge>
          <Badge tone={agent.sync_status === "synced" ? "green" : agent.sync_status === "failed" ? "red" : "amber"}>{syncLabel(agent.sync_status)}</Badge></span>}
        actions={(manage || can("calls.place")) && <div className="flex flex-wrap gap-2">
          {can("calls.place") && <Button variant="secondary" disabled={dirty} title={dirty ? "Save changes before testing this agent" : undefined} onClick={() => setPhoneTestOpen(true)}><PhoneOutgoing />Phone test call</Button>}
          {manage && <>
            {agent.sync_status !== "synced" && opts?.engine_ready && <Button variant="secondary" onClick={() => action("sync", "Published.")}><RefreshCw />Publish</Button>}
            {agent.status === "active"
              ? <Confirm trigger={<Button variant="secondary"><Power />Deactivate</Button>} title="Deactivate this agent?" description="It will stop answering calls on any assigned numbers." confirmLabel="Deactivate" onConfirm={() => action("deactivate", "Agent deactivated.")} />
              : <Button variant="secondary" disabled={dirty || agent.activation_problems.length > 0} title={dirty ? "Save your changes first" : undefined} onClick={() => action("activate", "Agent is now active.")}><CheckCircle2 />Activate</Button>}
            <Button onClick={save} loading={saving} disabled={!dirty}><Save />Save changes</Button>
          </>}
        </div>} />
      {agent.sync_error && agent.sync_status !== "synced" && <Alert tone={agent.sync_status === "failed" ? "error" : "warning"}>{agent.sync_error}</Alert>}
      {agent.status !== "active" && agent.activation_problems.length > 0 && (
        <Alert tone="info" title="Before this agent can go live">
          <ul className="ml-4 list-disc">{agent.activation_problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </Alert>
      )}
      <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-200">
        {TABS.map(([k, l]) => <button key={k} onClick={() => setParams({ tab: k }, { replace: true })}
          className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", tab === k ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")}>{l}</button>)}
      </div>
      {dirty && <div className="sticky top-2 z-10 flex items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-900">
        <span>You have unsaved changes.</span>
        <span className="flex items-center gap-2"><Input className="h-8 w-56 bg-white" placeholder="Version note (optional)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Version note" />
          <Button size="sm" variant="ghost" onClick={() => setDraft(toDraft(agent))}>Discard</Button><Button size="sm" onClick={save} loading={saving}>Save</Button></span>
      </div>}

      <fieldset disabled={ro} className="contents">
        {tab === "basics" && (
          <Card><CardBody className="grid gap-5 md:grid-cols-2">
            <Field label="Agent name" htmlFor="name" error={errors.name}><Input id="name" value={draft.name} maxLength={120} onChange={(e) => set("name", e.target.value)} /></Field>
            <Field label="Default language" htmlFor="language" error={errors.language} hint="The agent starts in this language, then can switch to another selected language when the caller speaks it.">
              <Select id="language" value={draft.language} onChange={(e) => {
                const language = e.target.value;
                const supported = draft.supported_languages.includes(language)
                  ? draft.supported_languages
                  : draft.supported_languages.length >= 32
                    ? [...draft.supported_languages.filter((code) => code !== draft.language).slice(0, 31), language]
                    : [...draft.supported_languages, language];
                set("language", language);
                set("voice_id", draft.language_voices[language] ?? null);
                set("supported_languages", [...new Set(supported)]);
              }}>
                {opts?.languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
              </Select></Field>
            <Field label="Also support" htmlFor="supported-languages" hint="Select every language callers can use (up to 32 total). The default language is always included." className="md:col-span-2">
              <div id="supported-languages" className="grid max-h-52 gap-2 overflow-y-auto rounded-xl border border-slate-200 p-3 sm:grid-cols-2 lg:grid-cols-3">
                {opts?.languages.map((l) => {
                  const checked = draft.supported_languages.includes(l.code);
                  return <label key={l.code} className="flex items-center gap-2 text-sm text-slate-700">
                    <input type="checkbox" checked={checked} disabled={l.code === draft.language || (!checked && draft.supported_languages.length >= 32)} onChange={(e) => {
                      const supported = e.target.checked
                        ? [...new Set([...draft.supported_languages, l.code])]
                        : draft.supported_languages.filter((code) => code !== l.code);
                      const voices = { ...draft.language_voices };
                      if (!e.target.checked) delete voices[l.code];
                      set("supported_languages", supported);
                      set("language_voices", voices);
                    }} className="size-4 rounded accent-brand-600" />
                    {l.name}{l.code === draft.language ? " (default)" : ""}
                  </label>;
                })}
              </div>
            </Field>
            <Field label="Purpose" htmlFor="purpose" className="md:col-span-2"><Input id="purpose" value={draft.purpose} maxLength={200} onChange={(e) => set("purpose", e.target.value)} placeholder="e.g. Book dental appointments" /></Field>
            <Field label="Greeting" htmlFor="first_message" error={errors.first_message} hint="The first thing the agent says when a call connects." className="md:col-span-2">
              <Textarea id="first_message" rows={2} value={draft.first_message} maxLength={1000} onChange={(e) => set("first_message", e.target.value)} /></Field>
            <Field label="Instructions" htmlFor="system_prompt" error={errors.system_prompt} hint="Describe the agent's role, what it should do and what it must never do." className="md:col-span-2">
              <Textarea id="system_prompt" rows={9} value={draft.system_prompt} maxLength={20000} onChange={(e) => set("system_prompt", e.target.value)} /></Field>
            <Field label="Internal description" htmlFor="description" hint="Only visible to your team." className="md:col-span-2">
              <Input id="description" value={draft.description} maxLength={500} onChange={(e) => set("description", e.target.value)} /></Field>
            {agent.voice && opts?.engine_ready && <div className="md:col-span-2"><PlayButton path={`/agents/${agent.id}/preview-greeting`} body={{ text: draft.first_message }} label="Hear greeting" /></div>}
          </CardBody></Card>
        )}
        {tab === "voice" && <VoiceTab draft={draft} set={set} setS={setS} errors={errors} engineReady={!!opts?.engine_ready} />}
        {tab === "behaviour" && (
          <Card><CardBody className="grid gap-5 md:grid-cols-2">
            <Field label="Personality" htmlFor="personality"><Input id="personality" value={draft.settings.personality} maxLength={300} onChange={(e) => setS("personality", e.target.value)} placeholder="Warm, patient and reassuring" /></Field>
            <Field label="Speaking style" htmlFor="speaking_style"><Input id="speaking_style" value={draft.settings.speaking_style} maxLength={300} onChange={(e) => setS("speaking_style", e.target.value)} placeholder="Short, clear sentences" /></Field>
            <Field label="Business details" htmlFor="business_context" hint="Opening hours, address, services, policies — facts the agent should know." className="md:col-span-2">
              <Textarea id="business_context" rows={5} value={draft.settings.business_context} maxLength={8000} onChange={(e) => setS("business_context", e.target.value)} /></Field>
            <Field label="Additional instructions" htmlFor="instructions" className="md:col-span-2"><Textarea id="instructions" rows={4} value={draft.settings.instructions} maxLength={8000} onChange={(e) => setS("instructions", e.target.value)} /></Field>
            <Field label="When the agent can't help, say" htmlFor="fallback_message"><Input id="fallback_message" value={draft.settings.fallback_message} maxLength={300} onChange={(e) => setS("fallback_message", e.target.value)} placeholder="Let me have someone from our team call you back." /></Field>
            <Field label="End the call when the caller says" htmlFor="end_call_phrases"><Input id="end_call_phrases" value={draft.settings.end_call_phrases} maxLength={500} onChange={(e) => setS("end_call_phrases", e.target.value)} placeholder="bye, that's all, thank you" /></Field>
            <DataCollection items={draft.settings.data_collection} onChange={(v) => setS("data_collection", v)} errors={errors} />
          </CardBody></Card>
        )}
        {tab === "knowledge" && <KnowledgeTab ids={draft.knowledge_base_ids} onChange={(v) => set("knowledge_base_ids", v)} />}
        {tab === "advanced" && (
          <Card><CardBody className="grid gap-5 md:grid-cols-2">
            <Field label="Response quality" htmlFor="model_tier" className="md:col-span-2">
              <div id="model_tier" className="grid gap-2 sm:grid-cols-3">
                {opts?.model_tiers.map((m) => (
                  <label key={m.key} className={cn("cursor-pointer rounded-xl border p-3 text-sm", draft.settings.model_tier === m.key ? "border-brand-500 bg-brand-50/60 ring-1 ring-brand-500" : "border-slate-200")}>
                    <input type="radio" name="model_tier" className="sr-only" checked={draft.settings.model_tier === m.key} onChange={() => setS("model_tier", m.key as AgentSettings["model_tier"])} />
                    <span className="font-semibold text-slate-900">{m.name}</span><span className="mt-0.5 block text-[13px] text-slate-500">{m.description}</span>
                  </label>
                ))}
              </div>
            </Field>
            <Slider id="temperature" label="Creativity" hint="Lower is more predictable; higher is more varied." value={draft.settings.temperature} min={0} max={1} step={0.05} onChange={(v) => setS("temperature", v)} />
            <Slider id="max_duration" label="Maximum call length" value={draft.settings.max_duration_seconds} min={60} max={3600} step={60} onChange={(v) => setS("max_duration_seconds", v)} format={(v) => `${v / 60} min`} />
            <Slider id="turn_timeout" label="Wait before prompting the caller" hint="Seconds of silence before the agent checks in." value={draft.settings.turn_timeout} min={1} max={30} step={1} onChange={(v) => setS("turn_timeout", v)} format={(v) => `${v}s`} />
            <Field label="Hang up after silence" htmlFor="silence" hint="Ends the call if the caller stays silent this long.">
              <Select id="silence" value={String(draft.settings.silence_end_call_timeout)} onChange={(e) => setS("silence_end_call_timeout", Number(e.target.value))}>
                <option value="-1">Never</option>{[15, 30, 60, 120].map((s) => <option key={s} value={s}>{s} seconds</option>)}
              </Select></Field>
          </CardBody></Card>
        )}
      </fieldset>
      {tab === "test" && (can("calls.place") ? (opts?.engine_ready ? <TestPanel agent={agent} /> : <Alert tone="warning">Testing becomes available once the voice engine is enabled for this platform.</Alert>)
        : <Alert tone="info">You don't have permission to place test calls.</Alert>)}
      {tab === "versions" && <Versions agent={agent} manage={manage} onRestored={refresh} dirty={dirty} />}
      {manage && tab === "basics" && (
        <Card className="border-rose-200"><CardHeader title="Delete agent" description="This permanently removes the agent and its version history." action={
          <Confirm danger trigger={<Button variant="danger-ghost" disabled={agent.status === "active"} title={agent.status === "active" ? "Deactivate first" : undefined}><Trash2 />Delete</Button>}
            title={`Delete "${agent.name}"?`} description="This can't be undone." confirmLabel="Delete agent"
            onConfirm={async () => { try { await del(`/agents/${agent.id}`); qc.invalidateQueries({ queryKey: ["agents"] }); toast.success("Agent deleted."); nav("/app/agents"); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't delete."); } }} />} />
        </Card>
      )}
      {phoneTestOpen && <TestCallDialog agentId={agent.id} onClose={() => setPhoneTestOpen(false)} />}
    </div>
  );
}

function VoiceTab({ draft, set, setS, errors, engineReady }: { draft: Draft; set: <K extends keyof Draft>(k: K, v: Draft[K]) => void; setS: <K extends keyof AgentSettings>(k: K, v: AgentSettings[K]) => void; errors: Record<string, string>; engineReady: boolean }) {
  const { data: opts } = useAgentOptions();
  const [voiceSearch, setVoiceSearch] = useState("");
  const queries = useQueries({ queries: draft.supported_languages.map((language) => ({
    queryKey: ["voices", "agent-language", language, voiceSearch],
    queryFn: () => get<{ items: VoiceItem[] }>(`/voices?page_size=100&language=${encodeURIComponent(language)}${voiceSearch.trim() ? `&q=${encodeURIComponent(voiceSearch.trim())}` : ""}`),
  })) });
  const loading = queries.some((query) => query.isLoading);
  const voicesByLanguage = Object.fromEntries(draft.supported_languages.map((language, index) => [language, queries[index]?.data?.items ?? []]));
  return (
    <div className="grid gap-5 lg:grid-cols-3">
      <Card className="lg:col-span-2"><CardHeader title="Default voice and optional language voices" action={<Link to="/app/voices" className="text-sm font-medium text-brand-600 hover:underline">Voice library</Link>} />
        <CardBody className="space-y-4">
          {!engineReady && <p className="text-sm text-slate-500">The voice library will appear once the voice engine is enabled.</p>}
          <Field label="Search the voice library" htmlFor="agent-voice-search" hint="Search by voice name, accent or style to find more of the library.">
            <Input id="agent-voice-search" value={voiceSearch} maxLength={60} onChange={(event) => setVoiceSearch(event.target.value)} placeholder="e.g. Tamil, Indian, warm" />
          </Field>
          {loading ? <Skeleton className="h-40" /> : draft.supported_languages.map((language) => {
            const options = voicesByLanguage[language] ?? [];
            const selectedId = language === draft.language ? draft.voice_id ?? "" : draft.language_voices[language] ?? "";
            const selected = options.find((voice) => voice.id === selectedId);
            const label = opts?.languages.find((item) => item.code === language)?.name ?? language;
            const update = (voiceId: string) => {
              const mapped = { ...draft.language_voices };
              if (voiceId) mapped[language] = voiceId;
              else delete mapped[language];
              set("language_voices", mapped);
              if (language === draft.language) set("voice_id", voiceId || null);
            };
            const isDefault = language === draft.language;
            return <Field key={language} label={`${label}${isDefault ? " (default)" : ""}`} htmlFor={`voice-${language}`}
              error={isDefault ? errors.voice_id : undefined}
              hint={isDefault ? "Choose the agent’s required default voice." : "Optional override. Leave empty to use the default voice."}>
              <div className="flex gap-2">
                <Select id={`voice-${language}`} value={selectedId} onChange={(e) => update(e.target.value)}>
                  <option value="">{isDefault ? "Choose a default voice" : "Use default voice"}</option>
                  {selectedId && !options.some((voice) => voice.id === selectedId) && <option value={selectedId}>Current selection (check availability)</option>}
                  {options.map((voice) => <option key={voice.id} value={voice.id} disabled={voice.is_usable === false}>{voice.name}{voice.gender ? ` — ${voice.gender}` : ""}{voice.accent ? `, ${voice.accent}` : ""}{voice.languages && voice.languages.length > 1 ? ` · ${voice.languages.map((code) => opts?.languages.find((item) => item.code === code)?.name ?? code).join("/")}` : ""}{voice.is_usable === false ? " — unavailable on connected voice plan" : ""}</option>)}
                </Select>
                {selectedId && <PlayButton path={`/voices/${selectedId}/preview`} size="icon" label={`Preview ${selected?.name ?? "selected voice"}`} />}
              </div>
              {!options.length && <p className="mt-1 text-xs text-slate-500">No voices found. Try a different search.</p>}
            </Field>;
          })}
          <p className="text-xs text-slate-500">The agent always starts with the default voice. Language overrides are optional; when one is blank, the default voice is used.</p>
        </CardBody></Card>
      <Card><CardHeader title="Voice tuning" /><CardBody className="space-y-4">
        <Slider id="stability" label="Stability" hint="Higher sounds steadier; lower is more expressive." value={draft.settings.stability} min={0} max={1} step={0.05} onChange={(v) => setS("stability", v)} />
        <Slider id="similarity" label="Clarity" hint="How closely to match the original voice." value={draft.settings.similarity_boost} min={0} max={1} step={0.05} onChange={(v) => setS("similarity_boost", v)} />
        {draft.supported_languages.length === 1
          ? <Slider id="speed" label="Speaking speed" value={draft.settings.speed} min={0.7} max={1.2} step={0.05} onChange={(v) => setS("speed", v)} format={(v) => `${v.toFixed(2)}×`} />
          : <p className="text-sm text-slate-500">Speaking speed is controlled by the multilingual voice model.</p>}
      </CardBody></Card>
    </div>
  );
}

function DataCollection({ items, onChange, errors }: { items: AgentSettings["data_collection"]; onChange: (v: AgentSettings["data_collection"]) => void; errors: Record<string, string> }) {
  const upd = (i: number, k: "name" | "description", v: string) => onChange(items.map((it, j) => (j === i ? { ...it, [k]: k === "name" ? v.toLowerCase().replace(/[^a-z0-9_]/g, "_") : v } : it)));
  return (
    <div className="md:col-span-2">
      <p className="text-sm font-medium text-slate-800">Information to capture from each call</p>
      <p className="mb-2 text-[13px] text-slate-500">Extracted after the call and shown in conversation details.</p>
      <div className="space-y-2">
        {items.map((it, i) => (
          <div key={i} className="flex gap-2">
            <Input className="w-48" value={it.name} placeholder="field_name" aria-label="Field name" onChange={(e) => upd(i, "name", e.target.value)} />
            <Input value={it.description} placeholder="What to capture" aria-label="Field description" onChange={(e) => upd(i, "description", e.target.value)} />
            <Button type="button" variant="ghost" size="icon" aria-label="Remove field" onClick={() => onChange(items.filter((_, j) => j !== i))}><X /></Button>
          </div>
        ))}
      </div>
      {Object.keys(errors).some((k) => k.startsWith("settings.data_collection")) && <p className="mt-1 text-xs text-rose-600">Field names must start with a letter and use only lowercase letters, numbers and underscores.</p>}
      {items.length < 20 && <Button type="button" variant="ghost" size="sm" className="mt-2" onClick={() => onChange([...items, { name: "", description: "" }])}><Plus />Add field</Button>}
    </div>
  );
}

function KnowledgeTab({ ids, onChange }: { ids: string[]; onChange: (v: string[]) => void }) {
  const { data, isLoading } = useKnowledgeBases();
  if (isLoading) return <Skeleton className="h-40" />;
  return (
    <Card><CardHeader title="Knowledge used by this agent" description="Only documents that finished processing are used." action={<Link to="/app/knowledge" className="text-sm font-medium text-brand-600 hover:underline">Manage knowledge</Link>} />
      <CardBody>
        {!data?.length ? <div className="py-8 text-center"><BookOpen className="mx-auto size-8 text-slate-300" /><p className="mt-2 text-sm text-slate-500">No knowledge bases yet. <Link to="/app/knowledge" className="font-medium text-brand-600">Create one</Link> to teach your agent about your business.</p></div> : (
          <ul className="space-y-2">{data.map((kb) => (
            <li key={kb.id}><label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 p-3 hover:bg-slate-50">
              <input type="checkbox" className="size-4 accent-brand-600" checked={ids.includes(kb.id)} onChange={(e) => onChange(e.target.checked ? [...ids, kb.id] : ids.filter((x) => x !== kb.id))} />
              <span className="flex-1"><span className="text-sm font-medium text-slate-900">{kb.name}</span>
                <span className="block text-xs text-slate-500">{kb.counts.ready} ready{kb.counts.failed ? ` · ${kb.counts.failed} failed` : ""}{kb.counts.processing + kb.counts.pending ? ` · ${kb.counts.processing + kb.counts.pending} processing` : ""}</span></span>
            </label></li>))}
          </ul>
        )}
      </CardBody></Card>
  );
}

function Versions({ agent, manage, onRestored, dirty }: { agent: AgentDetail; manage: boolean; onRestored: (a: AgentDetail) => void; dirty: boolean }) {
  const { data, isLoading } = useQuery({ queryKey: ["agent-versions", agent.id], queryFn: () => get<AgentVersion[]>(`/agents/${agent.id}/versions`) });
  const [open, setOpen] = useState<number | null>(null);
  if (isLoading) return <Skeleton className="h-40" />;
  return (
    <Card><CardHeader title="Version history" description="Every save creates a version. Restoring creates a new version from an older one." />
      <ul className="divide-y divide-slate-100">
        {data?.map((v) => (
          <li key={v.version} className="px-6 py-3">
            <div className="flex items-center gap-3">
              <History className="size-4 text-slate-400" />
              <div className="flex-1"><p className="text-sm font-medium text-slate-900">Version {v.version} {v.is_current && <Badge tone="green">Current</Badge>}</p>
                <p className="text-xs text-slate-500" title={dateTime(v.created_at)}>{v.note ?? "No note"} · {relative(v.created_at)}</p></div>
              <Button size="sm" variant="ghost" onClick={() => setOpen(open === v.version ? null : v.version)}>{open === v.version ? "Hide" : "View"}</Button>
              {manage && !v.is_current && <Confirm trigger={<Button size="sm" variant="secondary" disabled={dirty}><RotateCcw />Restore</Button>} title={`Restore version ${v.version}?`}
                description="The agent's settings will be replaced with this version. Your current settings stay in the history." confirmLabel="Restore"
                onConfirm={async () => { try { onRestored(await post<AgentDetail>(`/agents/${agent.id}/versions/${v.version}/restore`)); toast.success(`Restored version ${v.version}.`); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't restore."); } }} />}
            </div>
            {open === v.version && <dl className="mt-3 grid gap-2 rounded-lg bg-slate-50 p-3 text-[13px] sm:grid-cols-[140px_1fr]">
              <dt className="text-slate-500">Name</dt><dd>{v.snapshot.name}</dd>
              <dt className="text-slate-500">Greeting</dt><dd>{v.snapshot.first_message || "—"}</dd>
              <dt className="text-slate-500">Instructions</dt><dd className="whitespace-pre-wrap">{v.snapshot.system_prompt || "—"}</dd>
            </dl>}
          </li>
        ))}
      </ul>
    </Card>
  );
}
