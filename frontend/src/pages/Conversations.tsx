import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowLeft, ArrowUpRight, Download, Globe, MessageSquareText, RefreshCw, Search } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardBody, CardHeader, EmptyState, Input, PageHeader, Select, Skeleton, Table, Td } from "@/components/ui/primitives";
import { ApiError, audioUrl, get, post } from "@/lib/api";
import type { ConversationDetail, ConversationRow } from "@/lib/types";
import { dateTime, downloadCsv } from "@/lib/utils";
import { useAgents } from "./agents/hooks";

type List = { items: ConversationRow[]; total: number; page: number; page_size: number };
export const fmtDur = (s: number) => (s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`);
const outcomeTone = (o: string | null) => (o === "successful" ? "green" : o === "unsuccessful" ? "red" : "neutral") as "green" | "red" | "neutral";

function Who({ c }: { c: ConversationRow }) {
  if (c.channel === "browser") return <span className="inline-flex items-center gap-1.5 text-slate-600"><Globe className="size-3.5" />Browser test</span>;
  const Icon = c.direction === "inbound" ? ArrowDownLeft : ArrowUpRight;
  return <span className="inline-flex items-center gap-1.5"><Icon className={`size-3.5 ${c.direction === "inbound" ? "text-emerald-600" : "text-brand-600"}`} />{c.direction === "inbound" ? c.from_number : c.to_number}</span>;
}

export default function Conversations() {
  const { id } = useParams();
  return id ? <ConversationView id={id} /> : <ConversationList />;
}

function ConversationList() {
  const qc = useQueryClient();
  const { data: agents } = useAgents();
  const [f, setF] = useState({ q: "", agent_id: "", direction: "", channel: "", outcome: "", start: "", end: "" });
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ page: String(page), page_size: "25", ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) });
  const { data, isLoading } = useQuery({ queryKey: ["conversations", qs.toString()], queryFn: () => get<List>(`/conversations?${qs}`), placeholderData: keepPreviousData });
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  const [syncing, setSyncing] = useState(false);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <div className="space-y-6">
      <PageHeader title="Conversations" description="Every call your agents handled, with transcripts, summaries and recordings."
        actions={<div className="flex gap-2">
          <Button variant="secondary" loading={syncing} onClick={async () => {
            setSyncing(true);
            try { const r = await post<{ stored: number }>("/conversations/sync"); qc.invalidateQueries({ queryKey: ["conversations"] }); toast.success(r.stored ? `${r.stored} new conversation(s) loaded.` : "Everything is up to date."); }
            catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't refresh."); } finally { setSyncing(false); }
          }}><RefreshCw />Refresh</Button>
          <Button variant="secondary" disabled={!data?.items.length} onClick={() => downloadCsv("conversations.csv", (data?.items ?? []).map((c) => ({
            started: c.started_at, agent: c.agent?.name, channel: c.channel, direction: c.direction, from: c.from_number, to: c.to_number,
            duration_seconds: c.duration_seconds, outcome: c.outcome, call_status: c.call_status, summary: c.summary, demo: c.is_demo })))}><Download />Export</Button>
        </div>} />
      <Card><CardBody className="grid gap-3 md:grid-cols-4 xl:grid-cols-7">
        <div className="relative md:col-span-2"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" /><Input className="pl-9" placeholder="Search number or summary" value={f.q} onChange={(e) => set("q", e.target.value)} aria-label="Search conversations" /></div>
        <Select aria-label="Agent" value={f.agent_id} onChange={(e) => set("agent_id", e.target.value)}><option value="">All agents</option>{agents?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select>
        <Select aria-label="Direction" value={f.direction} onChange={(e) => set("direction", e.target.value)}><option value="">All directions</option><option value="inbound">Inbound</option><option value="outbound">Outbound</option></Select>
        <Select aria-label="Channel" value={f.channel} onChange={(e) => set("channel", e.target.value)}><option value="">Calls & tests</option><option value="phone">Phone calls</option><option value="browser">Browser tests</option></Select>
        <Input type="date" aria-label="From date" value={f.start} onChange={(e) => set("start", e.target.value)} />
        <Input type="date" aria-label="To date" value={f.end} onChange={(e) => set("end", e.target.value)} />
      </CardBody></Card>
      {isLoading ? <Skeleton className="h-72" /> : !data?.items.length ? (
        <Card><EmptyState icon={MessageSquareText} title="No conversations yet" description="Conversations appear here after your agents handle calls or browser tests." /></Card>
      ) : (
        <Card>
          <Table head={["When", "Caller / callee", "Agent", "Duration", "Outcome", "Summary"]}>
            {data.items.map((c) => (
              <tr key={c.id} className="border-t border-slate-100 hover:bg-slate-50">
                <Td className="whitespace-nowrap"><Link to={`/app/conversations/${c.id}`} className="font-medium text-slate-900 hover:text-brand-700">{dateTime(c.started_at)}</Link>{c.is_demo && <Badge tone="violet" className="ml-2">Demo</Badge>}</Td>
                <Td><Who c={c} /></Td>
                <Td>{c.agent?.name ?? "—"}</Td>
                <Td>{fmtDur(c.duration_seconds)}</Td>
                <Td><Badge tone={c.call_status && !["completed"].includes(c.call_status) ? "amber" : outcomeTone(c.outcome)}>{c.call_status && c.call_status !== "completed" ? c.call_status.replace("_", " ") : c.outcome ?? c.status}</Badge></Td>
                <Td className="max-w-sm"><p className="line-clamp-2 text-[13px] text-slate-600">{c.summary ?? "—"}</p></Td>
              </tr>
            ))}
          </Table>
        </Card>
      )}
      {data && pages > 1 && <div className="flex items-center justify-center gap-3 text-sm">
        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <span className="text-slate-500">Page {page} of {pages} · {data.total} conversations</span>
        <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
      </div>}
    </div>
  );
}

function Recording({ id }: { id: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  const [msg, setMsg] = useState("");
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  if (url) return <audio controls src={url} className="w-full" autoPlay />;
  return (
    <div>
      <Button variant="secondary" loading={state === "loading"} onClick={async () => {
        setState("loading");
        try { setUrl(await audioUrl(`/conversations/${id}/recording`)); setState("idle"); }
        catch (e) { setState("error"); setMsg(e instanceof ApiError ? e.message : "Couldn't load the recording."); }
      }}>Load recording</Button>
      {state === "error" && <p className="mt-2 text-sm text-rose-600">{msg}</p>}
    </div>
  );
}

function ConversationView({ id }: { id: string }) {
  const { data: c, isLoading, error } = useQuery({ queryKey: ["conversation", id], queryFn: () => get<ConversationDetail>(`/conversations/${id}`) });
  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !c) return <Alert tone="error" title="Conversation not found"><Link to="/app/conversations" className="underline">Back to conversations</Link></Alert>;
  const data = Object.entries(c.collected_data ?? {}).filter(([, v]) => v !== null && v !== "");
  return (
    <div className="space-y-5">
      <Link to="/app/conversations" className="inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" />All conversations</Link>
      <PageHeader title={c.channel === "browser" ? "Browser test" : `${c.direction === "inbound" ? "Call from" : "Call to"} ${c.direction === "inbound" ? c.from_number : c.to_number}`}
        description={`${dateTime(c.started_at)} · ${fmtDur(c.duration_seconds)} · ${c.agent?.name ?? "Unknown agent"}`}
        badge={<span className="flex gap-1.5"><Badge tone={outcomeTone(c.outcome)}>{c.outcome ?? c.status}</Badge>{c.is_demo && <Badge tone="violet">Demo data</Badge>}</span>} />
      {c.failure_reason && <Alert tone="warning">{c.failure_reason}</Alert>}
      <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
        <Card><CardHeader title="Transcript" />
          <CardBody className="space-y-2">
            {!c.transcript.length ? <p className="text-sm text-slate-500">No transcript was recorded.</p> : c.transcript.map((t, i) => (
              <div key={i} className={`flex ${t.role === "user" ? "justify-end" : ""}`}>
                <div className={`max-w-[80%] rounded-2xl px-3 py-2 text-sm ${t.role === "user" ? "bg-slate-100 text-slate-800" : "bg-brand-50 text-slate-800"}`}>
                  <p className="mb-0.5 text-[11px] font-medium uppercase tracking-wide text-slate-400">{t.role === "user" ? "Caller" : "Agent"}{t.time != null ? ` · ${fmtDur(Math.round(t.time))}` : ""}</p>{t.message}
                </div>
              </div>
            ))}
          </CardBody></Card>
        <div className="space-y-5">
          <Card><CardHeader title="Summary" /><CardBody className="space-y-2 text-sm text-slate-700">
            <p>{c.summary ?? "No summary available."}</p>
            {c.intent && <p><span className="text-slate-500">Intent:</span> {c.intent}</p>}
            {c.sentiment && <p><span className="text-slate-500">Sentiment:</span> {c.sentiment}</p>}
            {c.follow_up_required && <Badge tone="amber">Follow-up needed</Badge>}
          </CardBody></Card>
          {data.length > 0 && <Card><CardHeader title="Captured information" /><CardBody>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">{data.map(([k, v]) => <Fragment key={k}><dt className="text-slate-500">{k.replace(/_/g, " ")}</dt><dd className="text-slate-800">{String(v)}</dd></Fragment>)}</dl>
          </CardBody></Card>}
          {c.channel === "phone" && <Card><CardHeader title="Call details" /><CardBody className="text-sm">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5"><dt className="text-slate-500">From</dt><dd>{c.from_number}</dd><dt className="text-slate-500">To</dt><dd>{c.to_number}</dd>
              <dt className="text-slate-500">Status</dt><dd className="capitalize">{c.call_status?.replace("_", " ")}</dd>{c.purpose === "test" && <><dt className="text-slate-500">Type</dt><dd>Test call</dd></>}</dl>
          </CardBody></Card>}
          {c.has_recording && <Card><CardHeader title="Recording" /><CardBody><Recording id={c.id} /></CardBody></Card>}
        </div>
      </div>
    </div>
  );
}
