import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowRight, Bot, CheckCircle2, Clock, Download, PhoneCall, PhoneIncoming, PhoneMissed, PhoneOff, Sparkles, Timer } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardBody, CardHeader, EmptyState, PageHeader, Select, Skeleton, StatCard } from "@/components/ui/primitives";
import { get } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { downloadCsv, humanizeAction, num, relative } from "@/lib/utils";

const RANGES = { 7: "Last 7 days", 30: "Last 30 days", 90: "Last 90 days" } as const;
const iso = (d: Date) => d.toISOString().slice(0, 10);
const C = { brand: "#6366f1", violet: "#a855f7", green: "#10b981", red: "#f43f5e", slate: "#cbd5e1" };

function SetupChecklist() {
  const { workspace } = useAuth();
  const done = new Set(workspace?.onboarding.completed_steps ?? []);
  const items = [["profile", "Complete your business profile"], ["plan", "Choose a plan"], ["connect", "Connect your phone system"], ["agent", "Create your first AI agent"]];
  const remaining = items.filter(([k]) => !done.has(k)).length;
  if (!remaining) return null;
  return (
    <Card className="mb-6 overflow-hidden">
      <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
        <div className="grid size-11 shrink-0 place-items-center rounded-xl brand-gradient text-white"><Sparkles className="size-5" /></div>
        <div className="flex-1">
          <p className="font-semibold">Finish setting up Auralink</p>
          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
            {items.map(([k, l]) => <span key={k} className={done.has(k) ? "text-slate-400 line-through" : "text-slate-600"}><CheckCircle2 className={`mr-1 inline size-4 ${done.has(k) ? "text-emerald-500" : "text-slate-300"}`} />{l}</span>)}
          </div>
        </div>
        <Button asChild><Link to="/onboarding">Continue setup<ArrowRight /></Link></Button>
      </div>
    </Card>
  );
}

export default function Dashboard() {
  const [days, setDays] = useState<7 | 30 | 90>(30);
  const end = new Date();
  const start = new Date(Date.now() - (days - 1) * 86400000);
  const { data, isLoading, error } = useQuery({
    queryKey: ["dashboard", days],
    queryFn: () => get(`/dashboard/summary?start=${iso(start)}&end=${iso(end)}`),
  });

  const c = data?.counts;
  const hasCalls = (c?.calls ?? 0) > 0;
  return (
    <>
      <PageHeader title="Dashboard" description="How your AI agents are performing."
        badge={data?.includes_demo_data && <Badge tone="amber">Demo data</Badge>}
        actions={<>
          <Select aria-label="Date range" className="w-40" value={days} onChange={(e) => setDays(Number(e.target.value) as 7 | 30 | 90)}>
            {Object.entries(RANGES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Button variant="secondary" disabled={!data} onClick={() => downloadCsv(`auralink-calls-${iso(start)}-${iso(end)}.csv`, data.series)}><Download />Export</Button>
        </>} />
      <SetupChecklist />
      {error && <Alert tone="error">We couldn't load your dashboard. Please refresh.</Alert>}
      {data?.alerts?.map((a: any) => <Alert key={a.message} tone={a.level === "warning" ? "warning" : "info"} className="mb-4">{a.message}</Alert>)}
      {isLoading || !c ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Total calls" value={num(c.calls)} icon={PhoneCall} hint={`${num(c.inbound)} inbound · ${num(c.outbound)} outbound`} />
            <StatCard label="Answered" value={num(c.answered)} icon={PhoneIncoming} tone="green" hint={c.calls ? `${Math.round((c.answered / c.calls) * 100)}% answer rate` : "—"} />
            <StatCard label="Missed / failed" value={`${num(c.missed)} / ${num(c.failed)}`} icon={PhoneMissed} tone="red" />
            <StatCard label="Calling minutes" value={num(c.minutes)} icon={Timer} tone="violet"
              hint={data.limits.included_minutes ? `of ${num(data.limits.included_minutes)} included` : "No minutes included yet"} />
            <StatCard label="AI agents" value={num(c.agents)} icon={Bot} hint={`${num(c.active_agents)} active · plan allows ${data.limits.max_agents}`} />
            <StatCard label="Phone numbers" value={num(c.numbers)} icon={PhoneOff} tone="amber" hint={`Plan allows ${data.limits.max_numbers}`} />
            <StatCard label="Successful calls" value={num(c.successful)} icon={CheckCircle2} tone="green" />
            <StatCard label="Subscription" value={data.subscription?.plan ?? "None"} icon={Clock} hint={data.subscription ? `${data.subscription.status} · renews/ends ${relative(data.subscription.period_end)}` : <Link className="text-brand-600" to="/app/billing">Choose a plan</Link>} />
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Call volume" description="Answered and failed calls per day" />
              <CardBody>
                {hasCalls ? (
                  <ResponsiveContainer width="100%" height={260}>
                    <AreaChart data={data.series} margin={{ left: -20, right: 8 }}>
                      <defs><linearGradient id="ga" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C.brand} stopOpacity={0.3} /><stop offset="1" stopColor={C.brand} stopOpacity={0} /></linearGradient></defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" vertical={false} />
                      <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
                      <Area type="monotone" dataKey="answered" name="Answered" stroke={C.brand} fill="url(#ga)" strokeWidth={2} />
                      <Area type="monotone" dataKey="failed" name="Failed / missed" stroke={C.red} fill="transparent" strokeWidth={1.5} />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : <EmptyState icon={Activity} title="No calls yet" description="Once your AI agents start taking calls, daily volume will appear here." />}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Inbound vs outbound" />
              <CardBody>
                {hasCalls ? (
                  <ResponsiveContainer width="100%" height={260}>
                    <PieChart>
                      <Pie data={[{ name: "Inbound", value: c.inbound }, { name: "Outbound", value: c.outbound }]} dataKey="value" innerRadius={60} outerRadius={90} paddingAngle={3}>
                        <Cell fill={C.brand} /><Cell fill={C.violet} />
                      </Pie>
                      <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} /><Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                ) : <EmptyState icon={PhoneCall} title="Nothing to compare yet" />}
              </CardBody>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader title="Talk time" description="Minutes per day" />
              <CardBody>
                {hasCalls ? (
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={data.series} margin={{ left: -20, right: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" vertical={false} />
                      <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fontSize: 11, fill: "#64748b" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
                      <Bar dataKey="minutes" name="Minutes" fill={C.violet} radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <EmptyState icon={Timer} title="No talk time yet" />}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Recent activity" />
              <CardBody className="space-y-3">
                {data.recent_activity.length ? data.recent_activity.map((a: any, i: number) => (
                  <div key={i} className="flex items-start gap-3 text-sm">
                    <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand-500" />
                    <div className="min-w-0"><p className="truncate text-slate-700">{humanizeAction(a.action)}</p><p className="text-xs text-slate-400">{a.actor ?? "System"} · {relative(a.created_at)}</p></div>
                  </div>
                )) : <p className="text-sm text-slate-500">No activity yet.</p>}
              </CardBody>
            </Card>
          </div>

          <Card className="mt-6">
            <CardHeader title="Recent conversations" />
            {data.recent_conversations.length ? (
              <ul className="divide-y divide-slate-100">{data.recent_conversations.map((cv: any) => (
                <li key={cv.id} className="flex items-center justify-between px-6 py-3 text-sm">
                  <span className="flex items-center gap-2 font-medium text-slate-800">{cv.agent ?? "Agent"}{cv.is_demo && <Badge tone="amber">Demo</Badge>}</span>
                  <span className="text-slate-500">{cv.outcome?.replace(/_/g, " ") ?? "—"}</span>
                  <span className="tabular-nums text-slate-500">{Math.round(cv.duration_seconds / 60)}m {cv.duration_seconds % 60}s</span>
                  <span className="text-slate-400">{relative(cv.started_at)}</span>
                </li>))}
              </ul>
            ) : <EmptyState icon={Activity} title="No conversations yet" description="Transcripts and summaries appear here after each call." />}
          </Card>
        </>
      )}
    </>
  );
}
