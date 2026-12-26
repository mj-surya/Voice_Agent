import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Circle, ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { ApiError, get, post, put } from "@/lib/api";
import type { AgentDetail, KnowledgeBase, PhoneNumberItem, VoiceItem } from "@/lib/types";
import { TemplateGallery } from "../agents/AgentList";
import { PlayButton, useAgent, useAgentOptions, useAgents } from "../agents/hooks";
import TestPanel from "../agents/TestPanel";

type Step = "agent" | "configure" | "knowledge" | "test";

/** Onboarding steps 4–7, built on the same endpoints as the Agent Studio. */
export function AgentSteps({ step, done, onDone }: { step: Step; done: boolean; onDone: () => void }) {
  const { data: agents, isLoading } = useAgents();
  const first = agents?.[agents.length - 1];
  const { data: agent } = useAgent(first?.id);
  if (isLoading) return <Skeleton className="h-48" />;
  if (step === "agent") {
    if (first) return <div className="space-y-4"><Alert tone="success" title="Agent created">“{first.name}” is ready to configure.</Alert><Button onClick={onDone}>{done ? "Next" : "Continue"}<ChevronRight /></Button></div>;
    return <TemplateGallery compact onCreated={() => onDone()} />;
  }
  if (!first) return <Alert tone="info">Create your first agent in the previous step.</Alert>;
  if (!agent) return <Skeleton className="h-48" />;
  if (step === "configure") return <Configure agent={agent} onDone={onDone} />;
  if (step === "knowledge") return <QuickKnowledge agent={agent} onDone={onDone} />;
  return <TestStep agent={agent} onDone={onDone} done={done} />;
}

function Configure({ agent, onDone }: { agent: AgentDetail; onDone: () => void }) {
  const qc = useQueryClient();
  const { data: opts } = useAgentOptions();
  const [f, setF] = useState({ name: agent.name, language: agent.language, voice_id: agent.voice?.id ?? "", first_message: agent.first_message ?? "" });
  const { data: voices } = useQuery({ queryKey: ["voices", "onboarding", f.language], queryFn: () => get<{ items: VoiceItem[] }>(`/voices?page_size=100`) });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = async () => {
    setBusy(true); setErrors({});
    try {
      const a = await put<AgentDetail>(`/agents/${agent.id}`, {
        name: f.name, language: f.language, supported_languages: agent.supported_languages, language_voices: { ...agent.language_voices, [f.language]: f.voice_id },
        voice_id: f.voice_id || null, first_message: f.first_message,
        description: agent.description, purpose: agent.purpose, system_prompt: agent.system_prompt, settings: agent.settings,
        knowledge_base_ids: agent.knowledge_base_ids, version_note: "Configured during setup",
      });
      qc.setQueryData(["agent", a.id], a); qc.invalidateQueries({ queryKey: ["agents"] });
      onDone();
    } catch (e) { if (e instanceof ApiError) { setErrors(e.fields); toast.error(e.message); } } finally { setBusy(false); }
  };
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Field label="Agent name" htmlFor="o-name" error={errors.name}><Input id="o-name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <Field label="Language" htmlFor="o-lang"><Select id="o-lang" value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>{opts?.languages.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}</Select></Field>
      <Field label="Voice" htmlFor="o-voice" error={errors.voice_id} className="md:col-span-2">
        <div className="flex gap-2">
          <Select id="o-voice" value={f.voice_id} onChange={(e) => setF({ ...f, voice_id: e.target.value })}>
            <option value="">{voices?.items.length ? "Choose a voice" : "No voices available yet"}</option>
            {voices?.items.map((v) => <option key={v.id} value={v.id}>{v.name}{v.gender ? ` — ${v.gender}` : ""}{v.accent ? `, ${v.accent}` : ""}</option>)}
          </Select>
          {f.voice_id && <PlayButton path={`/voices/${f.voice_id}/preview`} />}
        </div>
      </Field>
      <Field label="Greeting" htmlFor="o-greet" className="md:col-span-2" error={errors.first_message}><Textarea id="o-greet" rows={2} value={f.first_message} onChange={(e) => setF({ ...f, first_message: e.target.value })} /></Field>
      <div className="flex items-center gap-3 md:col-span-2">
        <Button onClick={save} loading={busy} disabled={f.name.trim().length < 2}>Save and continue<ChevronRight /></Button>
        <Link to={`/app/agents/${agent.id}`} className="inline-flex items-center gap-1 text-sm text-brand-600 hover:underline">Open full editor<ExternalLink className="size-3.5" /></Link>
      </div>
    </div>
  );
}

function QuickKnowledge({ agent, onDone }: { agent: AgentDetail; onDone: () => void }) {
  const qc = useQueryClient();
  const { data: opts } = useAgentOptions();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const attached = agent.knowledge_base_ids.length > 0;
  const add = async () => {
    setBusy(true);
    try {
      const kb = await post<KnowledgeBase>("/knowledge-bases", { name: "Business information" });
      await post(`/knowledge-bases/${kb.id}/documents/text`, { name: "Business overview", text });
      const a = await put<AgentDetail>(`/agents/${agent.id}`, {
        name: agent.name, description: agent.description, purpose: agent.purpose, language: agent.language,
        supported_languages: agent.supported_languages, language_voices: agent.language_voices, voice_id: agent.voice?.id ?? null,
        first_message: agent.first_message, system_prompt: agent.system_prompt, settings: agent.settings,
        knowledge_base_ids: [...agent.knowledge_base_ids, kb.id], version_note: "Added business information",
      });
      qc.setQueryData(["agent", a.id], a); qc.invalidateQueries({ queryKey: ["knowledge-bases"] });
      toast.success("Business information added.");
      onDone();
    } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't add knowledge."); } finally { setBusy(false); }
  };
  if (attached) return <div className="space-y-4"><Alert tone="success">Your agent already uses {agent.knowledge_base_ids.length} knowledge base(s).</Alert><Button onClick={onDone}>Continue<ChevronRight /></Button></div>;
  if (opts && !opts.engine_ready) return <Alert tone="warning">Knowledge processing becomes available once the voice engine is enabled. You can skip this step for now.</Alert>;
  return (
    <div className="space-y-4">
      <Field label="Paste key facts about your business" htmlFor="o-kb" hint="Services, prices, opening hours, address, policies. You can upload documents and web pages later from the Knowledge base page.">
        <Textarea id="o-kb" rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Open Mon–Sat, 9am–7pm.\nConsultation: ₹500.\nAddress: ..."} />
      </Field>
      <Button onClick={add} loading={busy} disabled={text.trim().length < 20}>Add and continue<ChevronRight /></Button>
    </div>
  );
}

function TestStep({ agent, onDone, done }: { agent: AgentDetail; onDone: () => void; done: boolean }) {
  const { data: opts } = useAgentOptions();
  const [tested, setTested] = useState(done);
  useEffect(() => setTested(done), [done]);
  if (opts && !opts.engine_ready) return <Alert tone="warning">Testing becomes available once the voice engine is enabled for this platform. You can skip this step for now.</Alert>;
  return (
    <div className="space-y-4">
      <TestPanel agent={agent} onEnded={() => setTested(true)} />
      <Button onClick={onDone} disabled={!tested} title={tested ? undefined : "Run a test first"}>Continue<ChevronRight /></Button>
    </div>
  );
}

type NumList = { items: PhoneNumberItem[]; routing: { phone_system_connected: boolean; flow_configured: boolean } };

/** Step 8: a checklist driven by real state; completes only when a number is live with an active agent. */
export function GoLive({ done, onDone }: { done: boolean; onDone: () => void }) {
  const qc = useQueryClient();
  const { data: agents } = useAgents();
  const { data: nums } = useQuery({ queryKey: ["numbers"], queryFn: () => get<NumList>("/numbers") });
  const [busy, setBusy] = useState<string | null>(null);
  const agent = agents?.[agents.length - 1];
  const active = agents?.find((a) => a.status === "active");
  const live = nums?.items.find((n) => n.status === "active");
  const firstNum = nums?.items[0];
  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try { await fn(); qc.invalidateQueries({ queryKey: ["agents"] }); qc.invalidateQueries({ queryKey: ["numbers"] }); toast.success(ok); }
    catch (e) { toast.error(e instanceof ApiError ? e.message : "Something went wrong."); } finally { setBusy(null); }
  };
  const items: { ok: boolean; label: string; action?: JSX.Element }[] = [
    { ok: !!nums?.routing.phone_system_connected && !!nums.routing.flow_configured, label: "Phone service ready", action: <Link className="text-sm font-medium text-brand-600" to="/app/connections">View service</Link> },
    { ok: !!active, label: "An agent is active", action: agent && <Button size="sm" variant="secondary" loading={busy === "act"} onClick={() => run("act", () => post(`/agents/${agent.id}/activate`), "Agent activated.")}>Activate “{agent.name}”</Button> },
    { ok: !!firstNum, label: "A phone number is ready", action: <Link className="text-sm font-medium text-brand-600" to="/app/numbers">Buy phone number</Link> },
    { ok: !!live, label: "A number is live with your agent", action: firstNum && active ? <Button size="sm" variant="secondary" loading={busy === "assign"}
        onClick={() => run("assign", () => put(`/numbers/${firstNum.id}/agent`, { agent_id: active.id, direction: "both" }), "Number assigned.")}>Assign {active.name} to {firstNum.number}</Button> : undefined },
  ];
  return (
    <div className="space-y-4">
      <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
        {items.map((it) => (
          <li key={it.label} className="flex items-center gap-3 px-4 py-3">
            {it.ok ? <CheckCircle2 className="size-5 text-emerald-500" /> : <Circle className="size-5 text-slate-300" />}
            <span className={`flex-1 text-sm ${it.ok ? "text-slate-500" : "font-medium text-slate-800"}`}>{it.label}</span>
            {!it.ok && it.action}
          </li>
        ))}
      </ul>
      {live && <Alert tone="success" title="You're live">Calls to {live.number} are answered by {live.agent?.name}.</Alert>}
      <Button onClick={onDone} disabled={!live && !done}>Finish setup<ChevronRight /></Button>
    </div>
  );
}
