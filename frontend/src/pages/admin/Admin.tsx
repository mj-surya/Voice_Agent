import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, ArrowLeft, Building2, CircleDollarSign, Download, FileText, History, Layers, Pencil, Plus, RotateCcw, Search, ShieldAlert, TrendingUp, Upload, Users } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Select, Skeleton, StatCard, statusTone, Table, Td, Textarea } from "@/components/ui/primitives";
import { api, del, get, post, put, upload } from "@/lib/api";
import { applyServerErrors } from "@/lib/forms";
import type { Plan } from "@/lib/types";
import { dateOnly, dateTime, downloadCsv, humanizeAction, inr, num } from "@/lib/utils";

export function AdminOverview() {
  const [demo, setDemo] = useState(false);
  const { data: o, isLoading } = useQuery({ queryKey: ["admin-overview", demo], queryFn: () => get(`/admin/overview?include_demo=${demo}`, false) });
  if (isLoading || !o) return <Skeleton className="h-96" />;
  const f = o.finance;
  return (
    <>
      <PageHeader title="Platform overview" description="Customers, subscriptions, revenue and operations across Auralink."
        actions={<label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} className="accent-brand-600" />Include demo workspaces</label>} />
      {(o.webhooks.dead > 0) && <Alert tone="error" className="mb-4" title={`${o.webhooks.dead} event(s) need attention`}><Link to="/admin/webhooks" className="underline">Review failed event deliveries</Link></Alert>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Customers" value={num(o.customers.total)} icon={Building2} hint={`${o.customers.active} active · ${o.customers.suspended} suspended`} />
        <StatCard label="Subscriptions" value={num(o.subscriptions.total)} icon={Users} tone="violet" hint={`${o.subscriptions.active} paid · ${o.subscriptions.trialing} trial · ${o.subscriptions.cancelled} cancelled`} />
        <StatCard label="MRR" value={inr(f.mrr)} icon={TrendingUp} tone="green" hint={`ARR ${inr(f.arr)} · paid subscriptions only`} />
        <StatCard label="Calls" value={num(o.usage.calls)} icon={Activity} tone="amber" hint={`${num(o.usage.minutes)} min · ${num(o.usage.failed_calls)} failed · ${o.usage.active_campaigns} live campaigns`} />
      </div>
      <Card className="mt-6">
        <CardHeader title="Financial position" description="Revenue is net of tax. Gross profit uses actual costs only — estimates are shown separately and never mixed in." />
        <CardBody>
          {!f.has_cost_data && !Number(f.recognized_revenue) ? (
            <EmptyState icon={CircleDollarSign} title="No financial records yet" description="Revenue appears once payments are captured; costs appear once usage is reconciled or provider invoices are uploaded (both arrive with the finance release)." />
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {[["Recognised revenue", f.recognized_revenue], ["Actual costs", f.actual_costs], ["Gross profit", f.gross_profit], ["Estimated costs (not in profit)", f.estimated_costs]].map(([l, v]) => (
                <div key={l as string}><p className="text-xs text-slate-500">{l}</p><p className="text-xl font-semibold tabular-nums">{inr(v as string, { maximumFractionDigits: 2 })}</p></div>))}
              <div><p className="text-xs text-slate-500">Gross margin</p><p className="text-xl font-semibold tabular-nums">{Number(f.recognized_revenue) ? `${((Number(f.gross_profit) / Number(f.recognized_revenue)) * 100).toFixed(1)}%` : "—"}</p></div>
            </div>
          )}
        </CardBody>
      </Card>
    </>
  );
}

export function AdminCustomers() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["admin-customers", q, status], queryFn: () => get(`/admin/customers?q=${encodeURIComponent(q)}&status=${status}`, false) });
  return (
    <>
      <PageHeader title="Customers" description={data ? `${data.total} workspace(s)` : undefined}
        actions={<Button variant="secondary" disabled={!data?.items?.length} onClick={() => downloadCsv("auralink-customers.csv", data.items)}><Download />Export</Button>} />
      <Card>
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row">
          <div className="relative flex-1"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" /><Input aria-label="Search customers" placeholder="Search by business or owner email" className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <Select aria-label="Status filter" className="sm:w-44" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option><option value="active">Active</option><option value="suspended">Suspended</option></Select>
        </div>
        {isLoading ? <Skeleton className="m-4 h-40" /> : (
          <Table head={["Business", "Owner", "Plan", "Status", "Joined"]} empty={!data.items.length && <EmptyState icon={Users} title="No customers found" />}>
            {data.items.map((c: any) => (
              <tr key={c.id} className="hover:bg-slate-50">
                <Td><Link to={`/admin/customers/${c.id}`} className="font-medium text-brand-700 hover:underline">{c.name}</Link>{c.is_demo && <Badge tone="amber" className="ml-2">Demo</Badge>}<p className="text-xs text-slate-500">{c.industry ?? "—"}</p></Td>
                <Td><p>{c.owner_name}</p><p className="text-xs text-slate-500">{c.owner_email}</p></Td>
                <Td>{c.plan ?? "—"}{c.subscription_status && <Badge tone={statusTone(c.subscription_status)} className="ml-2">{c.subscription_status}</Badge>}</Td>
                <Td><Badge tone={statusTone(c.status)}>{c.status}</Badge></Td>
                <Td className="text-slate-500">{dateOnly(c.created_at)}</Td>
              </tr>))}
          </Table>
        )}
      </Card>
    </>
  );
}

export function AdminCustomerDetail() {
  const { id } = useParams();
  const qc = useQueryClient();
  const { data: c, isLoading } = useQuery({ queryKey: ["admin-customer", id], queryFn: () => get(`/admin/customers/${id}`, false) });
  const { data: plans = [] } = useQuery({ queryKey: ["admin-plans"], queryFn: () => get<Plan[]>("/admin/plans", false) });
  const [limitsOpen, setLimitsOpen] = useState(false);
  const [subOpen, setSubOpen] = useState(false);
  const [reason, setReason] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-customer", id] });
  const limitsForm = useForm<Record<string, string>>();
  const subForm = useForm<{ plan_code: string; billing_cycle: string; discount_percent: string; extra_agents: string }>();
  if (isLoading || !c) return <Skeleton className="h-96" />;
  return (
    <>
      <Link to="/admin/customers" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="size-4" />Customers</Link>
      <PageHeader title={c.name} description={`${c.owner.name} · ${c.owner.email}`} badge={<><Badge tone={statusTone(c.status)}>{c.status}</Badge>{c.is_demo && <Badge tone="amber">Demo</Badge>}</>}
        actions={c.status === "active"
          ? <Confirm danger title="Suspend this customer?" confirmLabel="Suspend" onConfirm={async () => { await post(`/admin/customers/${id}/suspend`, { reason: reason || null }, false); refresh(); toast.success("Customer suspended."); }}
              description={<div className="space-y-2"><p>Their team loses access until reactivated. Data is kept.</p><Textarea aria-label="Reason" placeholder="Reason (internal)" value={reason} onChange={(e) => setReason(e.target.value)} /></div>}
              trigger={<Button variant="danger-ghost"><ShieldAlert />Suspend</Button>} />
          : <Button variant="secondary" onClick={async () => { await post(`/admin/customers/${id}/activate`, undefined, false); refresh(); toast.success("Customer reactivated."); }}>Reactivate</Button>} />
      {c.suspended_reason && <Alert tone="warning" className="mb-4">Suspended: {c.suspended_reason}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="AI agents" value={c.counts.agents} hint={`limit ${c.limits.max_agents}`} />
        <StatCard label="Numbers" value={c.counts.numbers} hint={`limit ${c.limits.max_numbers}`} />
        <StatCard label="Calls" value={num(c.counts.calls)} hint={`${num(c.counts.minutes)} minutes`} />
        <StatCard label="Revenue / actual cost" value={`${inr(c.finance.revenue)} / ${inr(c.finance.actual_costs)}`} hint={`Estimated cost (excluded): ${inr(c.finance.estimated_costs)}`} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Subscription" action={<Button size="sm" variant="secondary" onClick={() => { subForm.reset({ plan_code: c.subscription?.plan.code ?? plans[0]?.code, billing_cycle: c.subscription?.billing_cycle ?? "monthly", discount_percent: String(c.subscription?.discount_percent ?? 0), extra_agents: String(c.subscription?.extra_agents ?? 0) }); setSubOpen(true); }}><Pencil />Change</Button>} />
          <CardBody>{c.subscription ? (
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-slate-500">Plan</dt><dd className="font-medium">{c.subscription.plan.name} (v{c.subscription.plan_version})</dd></div>
              <div><dt className="text-slate-500">Status</dt><dd><Badge tone={statusTone(c.subscription.status)}>{c.subscription.status}</Badge></dd></div>
              <div><dt className="text-slate-500">Cycle</dt><dd className="capitalize">{c.subscription.billing_cycle}</dd></div>
              <div><dt className="text-slate-500">Discount</dt><dd>{c.subscription.discount_percent}%</dd></div>
              <div><dt className="text-slate-500">Extra agents</dt><dd>{c.subscription.extra_agents}</dd></div>
              <div><dt className="text-slate-500">Period ends</dt><dd>{dateOnly(c.subscription.current_period_end)}</dd></div>
            </dl>) : <p className="text-sm text-slate-500">No subscription.</p>}</CardBody>
        </Card>
        <Card>
          <CardHeader title="Limits" description="Custom values override the plan." action={<Button size="sm" variant="secondary" onClick={() => { limitsForm.reset(Object.fromEntries(Object.entries(c.custom_limits).map(([k, v]) => [k, String(v)]))); setLimitsOpen(true); }}><Pencil />Edit</Button>} />
          <CardBody><dl className="grid grid-cols-2 gap-3 text-sm">{Object.entries(c.limits).map(([k, v]) => (
            <div key={k}><dt className="text-slate-500">{k.replace(/_/g, " ")}</dt><dd className="font-medium">{String(v)}{k in c.custom_limits && <Badge tone="violet" className="ml-1">custom</Badge>}</dd></div>))}</dl></CardBody>
        </Card>
        <Card>
          <CardHeader title="Team" />
          <ul className="divide-y divide-slate-100">{c.members.map((m: any) => <li key={m.email} className="flex justify-between px-6 py-2.5 text-sm"><span>{m.name} <span className="text-slate-400">{m.email}</span></span><span className="text-slate-500">{m.role}</span></li>)}</ul>
        </Card>
        <Card>
          <CardHeader title="Recent activity" />
          <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto">{c.audit.map((a: any, i: number) => <li key={i} className="flex justify-between px-6 py-2.5 text-sm"><span>{humanizeAction(a.action)}</span><span className="text-slate-400">{dateTime(a.created_at)}</span></li>)}</ul>
        </Card>
      </div>
      <Modal open={limitsOpen} onOpenChange={setLimitsOpen} title="Custom limits" description="Leave blank to use the plan's value."
        footer={<><Button variant="secondary" onClick={() => setLimitsOpen(false)}>Cancel</Button><Button onClick={limitsForm.handleSubmit(async (v) => {
          const body = Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "" && x != null).map(([k, x]) => [k, Number(x)]));
          try { await put(`/admin/customers/${id}/limits`, body, false); setLimitsOpen(false); refresh(); toast.success("Limits saved."); } catch (e) { applyServerErrors(e); }
        })}>Save</Button></>}>
        <div className="grid grid-cols-2 gap-3">{["max_agents", "max_numbers", "max_users", "max_concurrent_calls", "included_minutes", "included_ai_minutes"].map((k) => (
          <Field key={k} label={k.replace(/_/g, " ")} htmlFor={k}><Input id={k} type="number" min={0} placeholder={String(c.limits[k])} {...limitsForm.register(k)} /></Field>))}</div>
      </Modal>
      <Modal open={subOpen} onOpenChange={setSubOpen} title="Change subscription" description="Paid status is set only by verified payments."
        footer={<><Button variant="secondary" onClick={() => setSubOpen(false)}>Cancel</Button><Button onClick={subForm.handleSubmit(async (v) => {
          try { await put(`/admin/customers/${id}/subscription`, { ...v, discount_percent: v.discount_percent || "0", extra_agents: Number(v.extra_agents || 0) }, false); setSubOpen(false); refresh(); toast.success("Subscription updated."); } catch (e) { applyServerErrors(e); }
        })}>Save</Button></>}>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Plan" htmlFor="s-plan"><Select id="s-plan" {...subForm.register("plan_code")}>{plans.map((p) => <option key={p.code} value={p.code}>{p.name}</option>)}</Select></Field>
          <Field label="Billing cycle" htmlFor="s-cycle"><Select id="s-cycle" {...subForm.register("billing_cycle")}><option value="monthly">Monthly</option><option value="yearly">Yearly</option></Select></Field>
          <Field label="Discount %" htmlFor="s-disc"><Input id="s-disc" type="number" min={0} max={100} step="0.01" {...subForm.register("discount_percent")} /></Field>
          <Field label="Extra agents" htmlFor="s-extra"><Input id="s-extra" type="number" min={0} {...subForm.register("extra_agents")} /></Field>
        </div>
      </Modal>
    </>
  );
}

const money = z.string().regex(/^\d+(\.\d{1,2})?$/, "Enter an amount like 2999 or 2999.00");
const int = z.coerce.number().int().min(0, "Must be 0 or more");
const planSchema = z.object({
  code: z.string().regex(/^[a-z0-9][a-z0-9_-]{1,39}$/, "Lowercase letters, numbers, - or _"), name: z.string().min(2), description: z.string().optional(),
  monthly_price: money, yearly_price: money, overage_per_minute: money, extra_agent_price: money,
  included_minutes: int, included_ai_minutes: int, max_agents: int, max_numbers: int, max_users: z.coerce.number().int().min(1), max_concurrent_calls: int,
  trial_days: z.coerce.number().int().min(0).max(90), sort_order: z.coerce.number().int(), features: z.string(),
  is_active: z.boolean(), is_public: z.boolean(), is_enterprise: z.boolean(),
});
type PlanForm = z.infer<typeof planSchema>;

export function AdminPlans() {
  const qc = useQueryClient();
  const { data: plans = [] } = useQuery({ queryKey: ["admin-plans"], queryFn: () => get<Plan[]>("/admin/plans", false) });
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const [history, setHistory] = useState<Plan | null>(null);
  const { data: versions = [] } = useQuery({ queryKey: ["plan-versions", history?.id], queryFn: () => get<any[]>(`/admin/plans/${history!.id}/versions`, false), enabled: !!history });
  const f = useForm<PlanForm>({ resolver: zodResolver(planSchema) as any });
  const open = (p: Plan | "new") => {
    setEditing(p);
    const d = p === "new" ? { code: "", name: "", monthly_price: "0", yearly_price: "0", overage_per_minute: "0", extra_agent_price: "0", included_minutes: 0, included_ai_minutes: 0,
      max_agents: 1, max_numbers: 1, max_users: 1, max_concurrent_calls: 1, trial_days: 14, sort_order: plans.length + 1, features: "", is_active: true, is_public: true, is_enterprise: false, description: "" }
      : { ...p, description: p.description ?? "", features: p.features.join("\n"), monthly_price: String(p.monthly_price), yearly_price: String(p.yearly_price),
          overage_per_minute: String(p.overage_per_minute), extra_agent_price: String(p.extra_agent_price) };
    f.reset(d as any);
  };
  const save = f.handleSubmit(async (v) => {
    const body = { ...v, features: v.features.split("\n").map((s) => s.trim()).filter(Boolean) };
    try {
      if (editing === "new") await post("/admin/plans", body, false); else await put(`/admin/plans/${(editing as Plan).id}`, body, false);
      setEditing(null); qc.invalidateQueries({ queryKey: ["admin-plans"] }); toast.success("Plan saved. A new pricing version was recorded.");
    } catch (e) { applyServerErrors(e, f.setError); }
  });
  const E = f.formState.errors;
  return (
    <>
      <PageHeader title="Plans & pricing" description="Every pricing change creates a new version; existing subscribers keep the version they signed up on." actions={<Button onClick={() => open("new")}><Plus />New plan</Button>} />
      <Card>
        <Table head={["Plan", "Monthly", "Yearly", "Limits", "Subscribers", "Status", ""]} empty={!plans.length && <EmptyState icon={Layers} title="No plans" />}>
          {plans.map((p) => (
            <tr key={p.id}>
              <Td><p className="font-medium">{p.name} <span className="text-xs text-slate-400">v{p.version}</span></p><p className="text-xs text-slate-500">{p.code}</p></Td>
              <Td>{inr(p.monthly_price)}</Td><Td>{inr(p.yearly_price)}</Td>
              <Td className="text-xs text-slate-500">{p.max_agents} agents · {p.max_numbers} numbers · {p.max_users} users · {num(p.included_minutes)} min</Td>
              <Td>{p.subscribers}</Td>
              <Td><Badge tone={p.is_active ? "green" : "neutral"}>{p.is_active ? "Enabled" : "Disabled"}</Badge>{!p.is_public && <Badge className="ml-1">Private</Badge>}</Td>
              <Td className="whitespace-nowrap text-right">
                <Button size="icon" variant="ghost" aria-label={`History for ${p.name}`} onClick={() => setHistory(p)}><History /></Button>
                <Button size="icon" variant="ghost" aria-label={`Edit ${p.name}`} onClick={() => open(p)}><Pencil /></Button>
                {!p.subscribers && <Confirm danger title={`Delete ${p.name}?`} confirmLabel="Delete" description="Only plans that have never had subscribers can be deleted."
                  onConfirm={async () => { try { await del(`/admin/plans/${p.id}`, false); qc.invalidateQueries({ queryKey: ["admin-plans"] }); toast.success("Plan deleted."); } catch (e) { applyServerErrors(e); } }}
                  trigger={<Button size="sm" variant="danger-ghost">Delete</Button>} />}
              </Td>
            </tr>))}
        </Table>
      </Card>
      <Modal size="lg" open={!!editing} onOpenChange={(v) => !v && setEditing(null)} title={editing === "new" ? "New plan" : "Edit plan"} description="Prices are in INR, excluding GST."
        footer={<><Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button><Button loading={f.formState.isSubmitting} onClick={save}>Save plan</Button></>}>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Code" htmlFor="p-code" error={E.code?.message}><Input id="p-code" disabled={editing !== "new"} {...f.register("code")} /></Field>
          <Field label="Name" htmlFor="p-name" error={E.name?.message}><Input id="p-name" {...f.register("name")} /></Field>
          <Field label="Sort order" htmlFor="p-sort"><Input id="p-sort" type="number" {...f.register("sort_order")} /></Field>
          <Field label="Monthly price" htmlFor="p-m" error={E.monthly_price?.message}><Input id="p-m" {...f.register("monthly_price")} /></Field>
          <Field label="Yearly price" htmlFor="p-y" error={E.yearly_price?.message}><Input id="p-y" {...f.register("yearly_price")} /></Field>
          <Field label="Trial days" htmlFor="p-t" error={E.trial_days?.message}><Input id="p-t" type="number" {...f.register("trial_days")} /></Field>
          <Field label="Included minutes" htmlFor="p-im" error={E.included_minutes?.message}><Input id="p-im" type="number" {...f.register("included_minutes")} /></Field>
          <Field label="Included AI minutes" htmlFor="p-iai" error={E.included_ai_minutes?.message}><Input id="p-iai" type="number" {...f.register("included_ai_minutes")} /></Field>
          <Field label="Overage / minute" htmlFor="p-o" error={E.overage_per_minute?.message}><Input id="p-o" {...f.register("overage_per_minute")} /></Field>
          <Field label="Max agents" htmlFor="p-a" error={E.max_agents?.message}><Input id="p-a" type="number" {...f.register("max_agents")} /></Field>
          <Field label="Extra agent price" htmlFor="p-ea" error={E.extra_agent_price?.message}><Input id="p-ea" {...f.register("extra_agent_price")} /></Field>
          <Field label="Max numbers" htmlFor="p-n" error={E.max_numbers?.message}><Input id="p-n" type="number" {...f.register("max_numbers")} /></Field>
          <Field label="Max users" htmlFor="p-u" error={E.max_users?.message}><Input id="p-u" type="number" {...f.register("max_users")} /></Field>
          <Field label="Max simultaneous calls" htmlFor="p-c" error={E.max_concurrent_calls?.message}><Input id="p-c" type="number" {...f.register("max_concurrent_calls")} /></Field>
          <Field label="Description" htmlFor="p-d" className="sm:col-span-3"><Input id="p-d" {...f.register("description")} /></Field>
          <Field label="Features (one per line)" htmlFor="p-f" className="sm:col-span-3"><Textarea id="p-f" {...f.register("features")} /></Field>
          <div className="flex flex-wrap gap-5 text-sm sm:col-span-3">
            {(["is_active", "is_public", "is_enterprise"] as const).map((k) => <label key={k} className="flex items-center gap-2"><input type="checkbox" className="accent-brand-600" {...f.register(k)} />{{ is_active: "Enabled", is_public: "Shown on pricing page", is_enterprise: "Enterprise (sales-assisted)" }[k]}</label>)}
          </div>
        </div>
      </Modal>
      <Modal size="lg" open={!!history} onOpenChange={(v) => !v && setHistory(null)} title={`${history?.name} — pricing history`}>
        <ul className="space-y-2">{versions.map((v) => (
          <li key={v.version} className="rounded-xl border border-slate-200 p-3 text-sm"><p className="font-medium">Version {v.version} <span className="font-normal text-slate-400">· {dateTime(v.created_at)}</span></p>
            <p className="text-slate-600">{inr(v.snapshot.monthly_price)}/mo · {inr(v.snapshot.yearly_price)}/yr · {v.snapshot.max_agents} agents · {v.snapshot.included_minutes} min</p></li>))}</ul>
      </Modal>
    </>
  );
}

export function AdminIntegrations() {
  const { data, isLoading } = useQuery({ queryKey: ["admin-integrations"], queryFn: () => get("/admin/integrations", false) });
  if (isLoading || !data) return <Skeleton className="h-64" />;
  const services = ["voice_ai", "telephony", "payments", "email"].map((k) => data[k]);
  return (
    <>
      <PageHeader title="Infrastructure" description="Health of the services behind Auralink. Credentials are configured on the server and never displayed." />
      <div className="grid gap-4 md:grid-cols-2">{services.map((s: any) => (
        <Card key={s.name} className="p-5"><div className="flex items-center justify-between"><p className="font-semibold">{s.name}</p>
          <Badge tone={["connected", "configured", "per_customer", "smtp"].includes(s.status) ? "green" : s.status === "error" ? "red" : "amber"}>{s.status.replace(/_/g, " ")}</Badge></div>
          <p className="mt-2 text-sm text-slate-500">{s.message ?? (s.configured ? "Configured." : "Not configured — set the corresponding server environment variables.")}</p>
          {"callbacks_enabled" in s && <p className="mt-1 text-xs text-slate-500">Status callbacks: {s.callbacks_enabled ? "enabled" : "disabled (needs a public HTTPS API URL and callback token)"}</p>}
        </Card>))}</div>
      <Card className="mt-6">
        <CardHeader title="Feature availability" description="Driven by the capability registry. Nothing is shown to customers as working unless it is." />
        <Table head={["Feature", "Status", "Note"]}>
          {Object.entries(data.capabilities).map(([k, v]: any) => <tr key={k}><Td className="font-medium">{v.label}</Td><Td><Badge tone={statusTone(v.status)}>{v.status.replace(/_/g, " ")}</Badge></Td><Td className="text-slate-500">{v.note || "—"}</Td></tr>)}
        </Table>
      </Card>
    </>
  );
}

export function AdminWebhooks() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const { data = [] } = useQuery({ queryKey: ["admin-webhooks", status], queryFn: () => get<any[]>(`/admin/webhooks${status ? `?status=${status}` : ""}`, false) });
  return (
    <>
      <PageHeader title="Event delivery" description="Incoming events from connected services. Failed events retry automatically; dead events need manual replay."
        actions={<Select aria-label="Status" className="w-40" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option><option value="processed">Processed</option><option value="failed">Retrying</option><option value="dead">Dead</option></Select>} />
      <Card>
        <Table head={["Source", "Event", "Status", "Attempts", "Received", "Note", ""]} empty={!data.length && <EmptyState icon={Activity} title="No events" />}>
          {data.map((e) => <tr key={e.id}><Td>{e.source}</Td><Td>{e.event_type ?? "—"}</Td><Td><Badge tone={statusTone(e.status)}>{e.status}</Badge></Td><Td>{e.attempts}</Td><Td className="text-slate-500">{dateTime(e.created_at)}</Td>
            <Td className="max-w-xs truncate text-xs text-slate-500" title={e.last_error ?? ""}>{e.last_error ?? "—"}</Td>
            <Td>{e.status !== "processed" && <Button size="sm" variant="ghost" onClick={async () => { try { const r = await post(`/admin/webhooks/${e.id}/replay`, undefined, false); toast.success(`Replayed: ${r.status}`); qc.invalidateQueries({ queryKey: ["admin-webhooks"] }); } catch (err) { applyServerErrors(err); } }}><RotateCcw />Replay</Button>}</Td></tr>)}
        </Table>
      </Card>
    </>
  );
}

export function AdminAudit() {
  const [action, setAction] = useState("");
  const { data = [] } = useQuery({ queryKey: ["admin-audit", action], queryFn: () => get<any[]>(`/admin/audit-logs?limit=300${action ? `&action=${action}` : ""}`, false) });
  return (
    <>
      <PageHeader title="Audit log" description="All security-relevant and administrative actions across the platform."
        actions={<><Select aria-label="Filter" className="w-48" value={action} onChange={(e) => setAction(e.target.value)}><option value="">All actions</option><option value="admin.">Admin actions</option><option value="user.">Account events</option><option value="member.">Team changes</option><option value="connection.">Connections</option><option value="subscription.">Subscriptions</option></Select>
          <Button variant="secondary" disabled={!data.length} onClick={() => downloadCsv("auralink-audit.csv", data.map(({ details, ...r }) => ({ ...r, details: JSON.stringify(details) })))}><Download />Export</Button></>} />
      <Card>
        <Table head={["Action", "Actor", "Workspace", "IP", "When"]}>
          {data.map((a) => <tr key={a.id}><Td className="font-medium">{humanizeAction(a.action)}</Td><Td>{a.actor ?? "System"}</Td><Td>{a.workspace ?? "—"}</Td><Td className="text-slate-500">{a.ip_address ?? "—"}</Td><Td className="text-slate-500">{dateTime(a.created_at)}</Td></tr>)}
        </Table>
      </Card>
    </>
  );
}

function financeMoney(value: unknown, currency: string) {
  try { return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(Number(value ?? 0)); }
  catch { return `${currency} ${Number(value ?? 0).toFixed(2)}`; }
}

export function AdminFinance() {
  const qc = useQueryClient();
  const [demo, setDemo] = useState(false);
  const [service, setService] = useState("phone_system");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [periodStart, setPeriodStart] = useState("");
  const [periodEnd, setPeriodEnd] = useState("");
  const [amount, setAmount] = useState("");
  const [taxAmount, setTaxAmount] = useState("0");
  const [currency, setCurrency] = useState("INR");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState("");
  const [refundAmounts, setRefundAmounts] = useState<Record<string, string>>({});
  const { data, isLoading } = useQuery({ queryKey: ["admin-finance", demo], queryFn: () => get<any>(`/admin/finance?include_demo=${demo}`, false) });
  const { data: payments = [] } = useQuery({ queryKey: ["admin-payments", demo], queryFn: () => get<any[]>(`/admin/payments?include_demo=${demo}`, false) });

  const exportCsv = async () => {
    setBusy("export");
    try {
      const blob = await api<Blob>(`/admin/finance/export.csv?include_demo=${demo}`, { workspace: false, raw: true });
      const url = URL.createObjectURL(blob);
      const link = Object.assign(document.createElement("a"), { href: url, download: "auralink-finance.csv" });
      link.click(); URL.revokeObjectURL(url);
    } catch (e) { applyServerErrors(e); } finally { setBusy(""); }
  };
  const downloadInvoice = async (id: string, number: string) => {
    try {
      const blob = await api<Blob>(`/admin/finance/provider-invoices/${id}/file`, { workspace: false, raw: true });
      const url = URL.createObjectURL(blob);
      const link = Object.assign(document.createElement("a"), { href: url, download: `invoice-${number}.pdf` });
      link.click(); URL.revokeObjectURL(url);
    } catch (e) { applyServerErrors(e); }
  };
  const submitInvoice = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file) { toast.error("Choose an invoice file first."); return; }
    setBusy("invoice");
    const form = new FormData();
    form.set("service", service); form.set("invoice_number", invoiceNumber);
    form.set("period_start", periodStart); form.set("period_end", periodEnd);
    form.set("amount", amount); form.set("tax_amount", taxAmount); form.set("currency", currency); form.set("file", file);
    try {
      await upload("/admin/finance/provider-invoices", form);
      toast.success("Invoice uploaded and estimates reconciled.");
      event.currentTarget.reset();
      setInvoiceNumber(""); setAmount(""); setTaxAmount("0"); setFile(null);
      await qc.invalidateQueries({ queryKey: ["admin-finance"] });
    } catch (e) { applyServerErrors(e); } finally { setBusy(""); }
  };
  if (isLoading || !data) return <Skeleton className="h-96" />;
  return (
    <>
      <PageHeader title="Finance" description="Revenue and actual costs by currency. Totals stay separate when currencies differ."
        actions={<><label className="flex items-center gap-2 text-sm text-slate-600"><input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} className="accent-brand-600" />Include demo workspaces</label><Button variant="secondary" loading={busy === "export"} onClick={() => void exportCsv()}><Download />Export CSV</Button></>} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {(data.by_currency ?? []).map((row: any) => <Card key={row.currency}><CardHeader title={row.currency} /><CardBody className="grid grid-cols-2 gap-4 text-sm">
          <div><p className="text-slate-500">Recognised revenue</p><p className="mt-1 text-lg font-semibold">{financeMoney(row.recognized_revenue, row.currency)}</p></div>
          <div><p className="text-slate-500">Actual costs</p><p className="mt-1 text-lg font-semibold">{financeMoney(row.actual_costs, row.currency)}</p></div>
          <div><p className="text-slate-500">Gross profit</p><p className="mt-1 text-lg font-semibold">{financeMoney(row.gross_profit, row.currency)}</p></div>
          <div><p className="text-slate-500">Open estimates</p><p className="mt-1 text-lg font-semibold">{financeMoney(row.estimated_costs, row.currency)}</p></div>
        </CardBody></Card>)}
      </div>
      <Card className="mt-6"><CardHeader title="Upload a provider invoice" description="The uploaded amount is recorded as an actual cost. Matching estimates are marked reconciled and excluded from open estimates." />
        <CardBody><form className="grid gap-4 md:grid-cols-3" onSubmit={submitInvoice}>
          <Field label="Service" htmlFor="invoice-service"><Select id="invoice-service" value={service} onChange={(e) => setService(e.target.value)}><option value="phone_system">Phone system</option><option value="voice_service">Voice service</option><option value="payment_processing">Payment processing</option><option value="other">Other</option></Select></Field>
          <Field label="Invoice number" htmlFor="invoice-number"><Input id="invoice-number" required maxLength={80} value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} /></Field>
          <Field label="Currency" htmlFor="invoice-currency"><Input id="invoice-currency" required minLength={3} maxLength={3} pattern="[A-Z]{3}" value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} /></Field>
          <Field label="Period start" htmlFor="period-start"><Input id="period-start" required type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} /></Field>
          <Field label="Period end" htmlFor="period-end"><Input id="period-end" required type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} /></Field>
          <Field label="Amount before tax" htmlFor="invoice-amount"><Input id="invoice-amount" required type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></Field>
          <Field label="Tax amount" htmlFor="invoice-tax"><Input id="invoice-tax" type="number" min="0" step="0.01" value={taxAmount} onChange={(e) => setTaxAmount(e.target.value)} /></Field>
          <Field label="Invoice file" htmlFor="invoice-file" hint="PDF, CSV, or Excel; up to 20 MB."><Input id="invoice-file" required type="file" accept=".pdf,.csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          <div className="flex items-end"><Button type="submit" loading={busy === "invoice"}><Upload />Upload and reconcile</Button></div>
        </form></CardBody>
      </Card>
      <Card className="mt-6"><CardHeader title="Provider invoices" />
        <Table head={["Service", "Invoice", "Period", "Amount", "Tax", "File"]} empty={!data.provider_invoices?.length && <EmptyState icon={FileText} title="No provider invoices yet" description="Uploaded invoices appear here after reconciliation." />}>
          {(data.provider_invoices ?? []).map((i: any) => <tr key={i.id}><Td>{i.service}</Td><Td className="font-medium">{i.invoice_number}</Td><Td>{dateOnly(i.period_start)} – {dateOnly(i.period_end)}</Td><Td>{financeMoney(i.amount, i.currency)}</Td><Td>{financeMoney(i.tax_amount, i.currency)}</Td><Td>{i.has_file && <Button size="sm" variant="ghost" onClick={() => void downloadInvoice(i.id, i.invoice_number)}><Download />Download</Button>}</Td></tr>)}
        </Table>
      </Card>
      <Card className="mt-6"><CardHeader title="Captured payments" description="Refund requests are sent to the payment processor and confirmed by its signed event." />
        <Table head={["Workspace", "Date", "Payment", "Tax", "Method", "Status", "Refund"]}>
          {payments.map((p: any) => <tr key={p.id}><Td className="font-medium">{p.workspace}</Td><Td>{dateTime(p.paid_at ?? p.created_at)}</Td><Td>{financeMoney(p.amount, p.currency)}</Td><Td>{financeMoney(p.tax_amount, p.currency)}</Td><Td className="capitalize">{p.method ?? "—"}</Td><Td><Badge tone={statusTone(p.status)}>{p.status}</Badge></Td><Td>{p.status === "captured" && <div className="flex items-center gap-2"><Input aria-label={`Refund amount for ${p.workspace}`} className="w-28" type="number" min="0.01" max={Number(p.amount) + Number(p.tax_amount ?? 0)} step="0.01" value={refundAmounts[p.id] ?? ""} onChange={(e) => setRefundAmounts({ ...refundAmounts, [p.id]: e.target.value })} /><Confirm trigger={<Button size="sm" variant="danger-ghost" disabled={!refundAmounts[p.id]}>Refund</Button>} title="Request this refund?" description={`Request a ${p.currency} ${refundAmounts[p.id] || "0.00"} refund for ${p.workspace}. The request is processed by the payment provider.`} confirmLabel="Request refund" danger onConfirm={async () => { await post(`/admin/payments/${p.id}/refund`, { amount: refundAmounts[p.id], reason: "Platform admin refund" }, false); toast.success("Refund requested."); await qc.invalidateQueries({ queryKey: ["admin-payments"] }); }} /></div>}</Td></tr>)}
        </Table>
      </Card>
    </>
  );
}

const SETTING_LABELS: Record<string, string> = { branding: "Brand", localization: "Localisation", billing: "Billing defaults", security: "Security policy", maintenance: "Maintenance mode", notifications: "Notifications" };

function SettingCard({ k, value }: { k: string; value: Record<string, any> }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Record<string, any>>(value);
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <CardHeader title={SETTING_LABELS[k] ?? k} />
      <CardBody className="space-y-3">
        {Object.entries(draft).map(([f, v]) => (
          <Field key={f} label={f.replace(/_/g, " ")} htmlFor={`${k}-${f}`}>
            {typeof v === "boolean" ? <label className="flex items-center gap-2 text-sm"><input id={`${k}-${f}`} type="checkbox" className="accent-brand-600" checked={v} onChange={(e) => setDraft({ ...draft, [f]: e.target.checked })} />{v ? "On" : "Off"}</label>
              : Array.isArray(v) ? <Input id={`${k}-${f}`} value={v.join(", ")} placeholder="Comma separated" onChange={(e) => setDraft({ ...draft, [f]: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
              : <Input id={`${k}-${f}`} type={typeof v === "number" ? "number" : "text"} value={v} onChange={(e) => setDraft({ ...draft, [f]: typeof v === "number" ? Number(e.target.value) : e.target.value })} />}
          </Field>
        ))}
        <Button size="sm" loading={busy} onClick={async () => {
          setBusy(true);
          try { await put(`/admin/settings/${k}`, draft, false); qc.invalidateQueries({ queryKey: ["admin-settings"] }); toast.success(`${SETTING_LABELS[k]} saved.`); } catch (e) { applyServerErrors(e); } finally { setBusy(false); }
        }}>Save</Button>
      </CardBody>
    </Card>
  );
}

export function AdminSettings() {
  const { data } = useQuery({ queryKey: ["admin-settings"], queryFn: () => get<Record<string, any>>("/admin/settings", false) });
  if (!data) return <Skeleton className="h-96" />;
  return (
    <>
      <PageHeader title="Platform settings" description="Every change is recorded in the audit log." />
      <div className="grid gap-6 md:grid-cols-2">{Object.entries(data).map(([k, v]) => <SettingCard key={k} k={k} value={v} />)}</div>
    </>
  );
}
