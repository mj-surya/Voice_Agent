import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Mail, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardBody, CardHeader, Input, PageHeader, Skeleton, StatCard, Table, Td } from "@/components/ui/primitives";
import { ApiError, get, put } from "@/lib/api";

type Agent = { id: string; name: string; send_email_report: boolean };
type Settings = { recipients: string[]; enabled: boolean; per_call: boolean; daily: boolean; weekly: boolean; agents: Agent[] };
type Analytics = { calls: number; completed: number; failed: number; minutes: number; conversions: number; answer_rate: number; conversion_rate: number;
  outcomes: Record<string, number>; agents: { agent_id?: string; agent_name: string; calls: number; completed: number; failed: number; minutes: number; converted: number }[] };
const error = (e: unknown, fallback: string) => toast.error(e instanceof ApiError ? e.message : fallback);
const day = (d: Date) => d.toISOString().slice(0, 10);

export default function Reports() {
  const qc = useQueryClient();
  const now = new Date();
  const [start, setStart] = useState(day(new Date(now.getTime() - 29 * 86400000)));
  const [end, setEnd] = useState(day(now));
  const [recipients, setRecipients] = useState("");
  const [enabled, setEnabled] = useState(false);
  const [perCall, setPerCall] = useState(false);
  const [daily, setDaily] = useState(true);
  const [weekly, setWeekly] = useState(false);
  const [agentIds, setAgentIds] = useState<string[]>([]);
  const [initialized, setInitialized] = useState(false);
  const [saving, setSaving] = useState(false);
  const { data: settings, isLoading: settingsLoading } = useQuery({ queryKey: ["report-settings"], queryFn: () => get<Settings>("/reports/settings") });
  useEffect(() => {
    if (settings && !initialized) {
      setRecipients(settings.recipients.join(", ")); setEnabled(settings.enabled); setPerCall(settings.per_call);
      setDaily(settings.daily); setWeekly(settings.weekly); setAgentIds(settings.agents.filter((a) => a.send_email_report).map((a) => a.id));
      setInitialized(true);
    }
  }, [settings, initialized]);
  const { data, isLoading, error: loadError, refetch } = useQuery({ queryKey: ["analytics", start, end], queryFn: () => get<Analytics>(`/reports/analytics?start=${start}&end=${end}`) });
  const save = async () => {
    setSaving(true);
    try { await put("/reports/settings", { recipients: recipients.split(",").map((r) => r.trim()).filter(Boolean), enabled,
      per_call: perCall, daily, weekly, agent_ids: agentIds }); qc.invalidateQueries({ queryKey: ["report-settings"] }); toast.success("Report settings saved."); }
    catch (e) { error(e, "Couldn't save report settings."); } finally { setSaving(false); }
  };
  const selected = (id: string) => setAgentIds(agentIds.includes(id) ? agentIds.filter((x) => x !== id) : [...agentIds, id]);
  return <div className="space-y-6">
    <PageHeader title="Business analytics" description="Call performance and outcomes from your real conversations."
      actions={<Button variant="secondary" onClick={() => void refetch()}><RefreshCw />Refresh</Button>} />
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Calls" value={isLoading ? "—" : data?.calls ?? 0} icon={BarChart3} />
      <StatCard label="Completed" value={isLoading ? "—" : data?.completed ?? 0} tone="green" />
      <StatCard label="Call minutes" value={isLoading ? "—" : data?.minutes ?? 0} tone="violet" />
      <StatCard label="Conversions" value={isLoading ? "—" : data?.conversions ?? 0} tone="amber" hint={`${Math.round((data?.conversion_rate ?? 0) * 100)}% of completed calls`} />
    </div>
    <Card>
      <CardHeader title="Performance period" description="Choose up to one year of call data."
        action={<div className="flex items-center gap-2"><Input aria-label="Start date" type="date" className="w-40" value={start} onChange={(e) => setStart(e.target.value)} />
          <span className="text-slate-400">to</span><Input aria-label="End date" type="date" className="w-40" value={end} onChange={(e) => setEnd(e.target.value)} /></div>} />
      {loadError && <CardBody><Alert tone="error">{loadError instanceof ApiError ? loadError.message : "Couldn't load analytics."}</Alert></CardBody>}
      {isLoading ? <CardBody><Skeleton className="h-36" /></CardBody> : <CardBody className="grid gap-6 md:grid-cols-2">
        <div><h3 className="mb-2 text-sm font-semibold">Agent performance</h3><Table head={["Agent", "Calls", "Completed", "Minutes", "Conversions"]}>
          {(data?.agents ?? []).map((a) => <tr key={a.agent_id ?? "unassigned"} className="border-t border-slate-100"><Td>{a.agent_name}</Td><Td>{a.calls}</Td><Td>{a.completed}</Td><Td>{a.minutes.toFixed(1)}</Td><Td>{a.converted}</Td></tr>)}
          {!data?.agents.length && <tr><td colSpan={5} className="px-6 py-3.5 text-center text-slate-500">No calls in this period.</td></tr>}
        </Table></div>
        <div><h3 className="mb-2 text-sm font-semibold">Call outcomes</h3>{Object.keys(data?.outcomes ?? {}).length ? <ul className="divide-y divide-slate-100">{Object.entries(data?.outcomes ?? {}).map(([outcome, count]) => <li key={outcome} className="flex justify-between py-2 text-sm"><span className="capitalize text-slate-600">{outcome.replaceAll("_", " ")}</span><Badge>{count}</Badge></li>)}</ul> : <p className="py-4 text-sm text-slate-500">No conversation outcomes recorded.</p>}</div>
      </CardBody>}
    </Card>
    <Card>
      <CardHeader title="Email reports" description="Choose the summaries your workspace receives."
        action={<Button loading={saving} onClick={() => void save()}><Mail />Save settings</Button>} />
      {settingsLoading ? <CardBody><Skeleton className="h-48" /></CardBody> : <CardBody className="space-y-5">
        <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />Enable email reports</label>
        <label className="block space-y-1 text-sm font-medium text-slate-700">Recipients, comma separated<Input value={recipients} onChange={(e) => setRecipients(e.target.value)} placeholder="team@example.com" /></label>
        <div className="flex flex-wrap gap-5 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={perCall} onChange={(e) => setPerCall(e.target.checked)} />After each selected agent call</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={daily} onChange={(e) => setDaily(e.target.checked)} />Daily summary</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={weekly} onChange={(e) => setWeekly(e.target.checked)} />Weekly summary</label></div>
        <div><p className="mb-2 text-sm font-medium text-slate-700">Agents included in per-call reports</p>
          {!settings?.agents.length ? <p className="text-sm text-slate-500">Create an agent to enable call reports.</p> : <div className="grid gap-2 sm:grid-cols-2">{settings?.agents.map((a) => <label key={a.id} className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm"><input type="checkbox" checked={agentIds.includes(a.id)} onChange={() => selected(a.id)} />{a.name}</label>)}</div>}
        </div>
        {enabled && <Alert tone="info">Reports include call outcome and summary details. Email delivery uses your workspace mail configuration.</Alert>}
      </CardBody>}
    </Card>
  </div>;
}
