import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Megaphone, Pause, Play, Plus, RotateCcw, XCircle } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, EmptyState, Input, PageHeader, Select, Skeleton, Table, Td } from "@/components/ui/primitives";
import { ApiError, get, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { PhoneNumberItem } from "@/lib/types";
import { useAgents } from "./agents/hooks";

type Progress = Record<string, number>;
type Campaign = { id: string; name: string; status: string; phone_number_id?: string | null; schedule_at?: string; timezone: string;
  window_start: string; window_end: string; max_concurrency: number; total: number; progress: Progress };
type Contact = { id: string; first_name?: string; last_name?: string; phone_e164: string; tags: string[]; opt_out: boolean };
const error = (e: unknown, fallback: string) => toast.error(e instanceof ApiError ? e.message : fallback);
const label = (s: string) => s.replaceAll("_", " ");

export default function Campaigns() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const manage = can("campaigns.manage");
  const { data: campaigns, isLoading, error: loadError } = useQuery({ queryKey: ["campaigns"], queryFn: () => get<Campaign[]>("/campaigns"), refetchInterval: 10000 });
  const [creating, setCreating] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["campaigns"] });
  const control = async (c: Campaign, action: string) => {
    try { await post(`/campaigns/${c.id}/${action}`); refresh(); toast.success(`Campaign ${action === "start" ? "started" : action}.`); }
    catch (e) { error(e, "Couldn't update the campaign."); }
  };
  return <div className="space-y-6">
    <PageHeader title="Call campaigns" description="Schedule consent checked calls and follow their live progress."
      actions={manage && <Button onClick={() => setCreating(true)}><Plus />Create campaign</Button>} />
    <Alert tone="info" title="Calling safeguards">Each contact is checked against consent and the do-not-call list immediately before a call. Calling hours use each campaign's time zone.</Alert>
    {isLoading ? <Skeleton className="h-64" /> : loadError ? <Alert tone="error">{loadError instanceof ApiError ? loadError.message : "Couldn't load campaigns."}</Alert>
      : !campaigns?.length ? <Card><EmptyState icon={Megaphone} title="No campaigns yet" description={<>Add contacts with recorded consent, then schedule a campaign. <Link className="text-brand-700 underline" to="/app/contacts">Open contacts</Link>.</>} /></Card>
      : <Card><Table head={["Campaign", "Status", "Progress", "Calling hours", "Concurrency", "Actions"]}>
        {campaigns.map((c) => <tr key={c.id} className="border-t border-slate-100">
          <Td><p className="font-medium text-slate-900">{c.name}</p><p className="text-xs text-slate-500">{c.schedule_at ? `Starts ${new Date(c.schedule_at).toLocaleString()}` : c.phone_number_id ? "Ready to start" : "Connect a calling number to start"}</p></Td>
          <Td><Badge tone={c.status === "running" ? "green" : c.status === "failed" ? "red" : c.status === "paused" ? "amber" : "neutral"}>{label(c.status)}</Badge></Td>
          <Td><p className="font-medium">{(c.progress.completed ?? 0) + (c.progress.failed ?? 0) + (c.progress.skipped ?? 0)} / {c.total}</p>
            <p className="text-xs text-slate-500">{c.progress.in_progress ?? 0} active · {c.progress.queued ?? 0} queued · {c.progress.skipped ?? 0} skipped</p></Td>
          <Td>{c.window_start}–{c.window_end}<p className="text-xs text-slate-500">{c.timezone}</p></Td>
          <Td>{c.max_concurrency}</Td>
          <Td className="whitespace-nowrap">{manage && c.status === "draft" && <Button size="sm" variant="secondary" disabled={!c.phone_number_id} onClick={() => void control(c, "start")}><Play />Start</Button>}
            {manage && c.status === "scheduled" && <Button size="sm" variant="secondary" onClick={() => void control(c, "pause")}><Pause />Pause</Button>}
            {manage && c.status === "running" && <Button size="sm" variant="secondary" onClick={() => void control(c, "pause")}><Pause />Pause</Button>}
            {manage && c.status === "paused" && <Button size="sm" variant="secondary" onClick={() => void control(c, "resume")}><RotateCcw />Resume</Button>}
            {manage && !["completed", "cancelled"].includes(c.status) && <Confirm danger trigger={<Button size="icon" variant="ghost" aria-label={`Cancel ${c.name}`}><XCircle /></Button>}
              title="Cancel campaign?" description="Queued calls will be cancelled. A call already in progress may finish." confirmLabel="Cancel campaign" onConfirm={() => control(c, "cancel")} />}
          </Td>
        </tr>)}
      </Table></Card>}
    {creating && <CreateDialog onClose={() => setCreating(false)} onSaved={refresh} />}
  </div>;
}

function localDateTimeToUtc(value: string, zone: string): string {
  const [year, month, day, hour, minute] = value.split(/[T:-]/).map(Number);
  let guess = Date.UTC(year, month - 1, day, hour, minute);
  const formatter = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  for (let i = 0; i < 2; i++) {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(guess)).map((p) => [p.type, p.value]));
    const actual = Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute));
    guess += Date.UTC(year, month - 1, day, hour, minute) - actual;
  }
  return new Date(guess).toISOString();
}

function CreateDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { workspace } = useAuth();
  const { data: agents = [] } = useAgents();
  const { data: numbers } = useQuery({ queryKey: ["numbers"], queryFn: () => get<{ items: PhoneNumberItem[] }>("/numbers") });
  const { data: contacts } = useQuery({ queryKey: ["contacts", "campaign-audience"], queryFn: () => get<{ items: Contact[] }>("/contacts?limit=200") });
  const [name, setName] = useState("");
  const [agentId, setAgentId] = useState("");
  const [numberId, setNumberId] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [schedule, setSchedule] = useState("");
  const [zone, setZone] = useState(workspace?.timezone ?? "Asia/Kolkata");
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("21:00");
  const [concurrency, setConcurrency] = useState("1");
  const [busy, setBusy] = useState(false);
  const activeAgents = agents.filter((a) => a.status === "active");
  const liveNumbers = numbers?.items.filter((n) => n.status === "active" && n.can_outbound && n.routing_status === "ready") ?? [];
  const availableContacts = contacts?.items.filter((c) => !c.opt_out) ?? [];
  return <Modal open onOpenChange={(v) => !v && onClose()} size="lg" title="Create call campaign" description="Only contacts with recorded consent will be called. Opted-out and suppressed numbers are skipped."
    footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={!name.trim() || !agentId || !selected.length} onClick={async () => {
      setBusy(true);
      try {
        await post("/campaigns", { name, agent_id: agentId, phone_number_id: numberId, contact_ids: selected,
          schedule_at: schedule ? localDateTimeToUtc(schedule, zone) : null, timezone: zone, window_start: start, window_end: end,
          max_concurrency: Number(concurrency) });
        onSaved(); onClose(); toast.success("Campaign saved as a draft.");
      } catch (e) { error(e, "Couldn't create the campaign."); } finally { setBusy(false); }
    }}>Save draft</Button></>}>
    <div className="space-y-4">
      <label className="block space-y-1 text-xs font-medium text-slate-600">Campaign name<Input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-xs font-medium text-slate-600">AI agent<Select value={agentId} onChange={(e) => setAgentId(e.target.value)}><option value="">Choose an active agent</option>{activeAgents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Calling number<Select value={numberId} onChange={(e) => setNumberId(e.target.value)}><option value="">Choose a live number</option>{liveNumbers.map((n) => <option key={n.id} value={n.id}>{n.number}</option>)}</Select></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Schedule, optional<Input type="datetime-local" value={schedule} onChange={(e) => setSchedule(e.target.value)} /></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Time zone<Select value={zone} onChange={(e) => setZone(e.target.value)}><option value="Asia/Kolkata">Asia/Kolkata</option><option value="Asia/Dubai">Asia/Dubai</option><option value="Asia/Singapore">Asia/Singapore</option><option value="Europe/London">Europe/London</option><option value="America/New_York">America/New_York</option></Select></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Calling window starts<Input type="time" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Calling window ends<Input type="time" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Max concurrent calls<Input type="number" min="1" max={workspace?.limits?.max_concurrent_calls ?? 1} value={concurrency} onChange={(e) => setConcurrency(e.target.value)} /></label>
      </div>
      <div>
        <div className="mb-2 flex items-center justify-between"><p className="text-sm font-medium">Audience ({selected.length} selected)</p><Button size="sm" variant="ghost" onClick={() => setSelected(selected.length === availableContacts.length ? [] : availableContacts.map((c) => c.id))}>Toggle all</Button></div>
        {!availableContacts.length ? <Alert tone="warning">Add contacts first, and record a consent source before they can be called.</Alert> : <div className="max-h-52 space-y-1 overflow-y-auto rounded-xl border border-slate-200 p-2">
          {availableContacts.map((c) => <label key={c.id} className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-sm hover:bg-slate-50"><input type="checkbox" checked={selected.includes(c.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, c.id] : selected.filter((id) => id !== c.id))} />
            <span className="flex-1">{[c.first_name, c.last_name].filter(Boolean).join(" ") || c.phone_e164}<span className="ml-2 text-xs text-slate-500">{c.phone_e164}</span></span>{c.tags.map((t) => <Badge key={t}>{t}</Badge>)}
          </label>)}
        </div>}
      </div>
      {(!activeAgents.length || !liveNumbers.length) && <Alert tone="warning">{!activeAgents.length ? "Connect an active AI agent before saving this draft." : "You can save this draft now. Connect a live outbound number before starting it."}</Alert>}
    </div>
  </Modal>;
}
