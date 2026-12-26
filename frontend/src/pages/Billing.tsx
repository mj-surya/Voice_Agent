import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { CreditCard, Receipt } from "lucide-react";
import { Alert, Badge, Card, CardBody, CardHeader, EmptyState, PageHeader, Skeleton, statusTone, Table, Td } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { get, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Plan, Subscription } from "@/lib/types";
import { dateOnly, inr } from "@/lib/utils";
import { PlanPicker } from "./onboarding/OnboardingWizard";
import { toast } from "sonner";

function Meter({ label, used, max }: { label: string; used: number; max: number }) {
  const pct = max ? Math.min(100, Math.round((used / max) * 100)) : 0;
  return (
    <div>
      <div className="flex justify-between text-sm"><span className="text-slate-600">{label}</span><span className="tabular-nums font-medium">{used} / {max}</span></div>
      <div className="mt-1.5 h-2 rounded-full bg-slate-100"><div className={`h-2 rounded-full ${pct >= 90 ? "bg-rose-500" : "brand-gradient"}`} style={{ width: `${pct}%` }} /></div>
    </div>
  );
}

export default function Billing() {
  const qc = useQueryClient();
  const { can, reload } = useAuth();
  const [cycle, setCycle] = useState<"monthly" | "yearly">("monthly");
  const [busy, setBusy] = useState("");
  const [extraCount, setExtraCount] = useState(1);
  const { data, isLoading } = useQuery({ queryKey: ["billing"], queryFn: () => get<{ subscription: Subscription | null; limits: any; usage: any; payments_enabled: boolean }>("/billing/subscription") });
  const { data: invoices = [] } = useQuery({ queryKey: ["invoices"], queryFn: () => get<any[]>("/billing/invoices") });
  const { data: payments = [] } = useQuery({ queryKey: ["payments"], queryFn: () => get<any[]>("/billing/payments") });
  const { data: plans = [] } = useQuery({ queryKey: ["plans"], queryFn: () => get<Plan[]>("/plans", false), enabled: !!data?.payments_enabled });
  const sub = data?.subscription;
  const goToCheckout = async (path: string, body?: unknown) => {
    setBusy(path);
    try {
      const result = await post<{ checkout_url: string }>(path, body);
      window.location.assign(result.checkout_url);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Checkout couldn't start.");
    } finally { setBusy(""); }
  };
  return (
    <>
      <PageHeader title="Usage & billing" description="Your plan, what you've used, and your invoices." />
      {isLoading ? <Skeleton className="h-48" /> : (
        <div className="space-y-6">
          {!data?.payments_enabled && <Alert tone="info" title="Online payment isn't open yet">Trials run without payment. Paid activation, invoices and receipts will appear here once online payments launch.</Alert>}
          <div className="grid gap-6 lg:grid-cols-[1.2fr_1fr]">
            <Card>
              <CardHeader title="Current plan" action={sub && <Badge tone={statusTone(sub.status)}>{sub.status === "trialing" ? "Free trial" : sub.status}</Badge>} />
              <CardBody>
                {sub ? (
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div><p className="text-xs text-slate-500">Plan</p><p className="text-lg font-semibold">{sub.plan.name}</p><p className="text-xs capitalize text-slate-500">{sub.billing_cycle}</p></div>
                    <div><p className="text-xs text-slate-500">Price after trial</p><p className="text-lg font-semibold">{inr(sub.billing_cycle === "monthly" ? sub.plan.monthly_price : sub.plan.yearly_price)}</p><p className="text-xs text-slate-500">+ GST</p></div>
                    <div><p className="text-xs text-slate-500">{sub.status === "trialing" ? "Trial ends" : "Renews"}</p><p className="text-lg font-semibold">{dateOnly(sub.trial_ends_at ?? sub.current_period_end)}</p></div>
                  </div>
                ) : <EmptyState icon={CreditCard} title="No plan yet" description="Pick a plan below to start your free trial." />}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Plan usage" />
              <CardBody className="space-y-4">
                <Meter label="AI agents" used={data!.usage.agents} max={data!.limits.max_agents} />
                <Meter label="Phone numbers" used={data!.usage.numbers} max={data!.limits.max_numbers} />
                <Meter label="Team members (incl. pending invites)" used={data!.usage.users} max={data!.limits.max_users} />
              </CardBody>
            </Card>
          </div>
          {can("billing.manage") && (!sub || sub.status === "trialing") && (
            <Card><CardHeader title={sub ? "Change trial plan" : "Choose a plan"} /><CardBody>
              <PlanPicker currentCode={sub?.plan.code} onDone={() => { qc.invalidateQueries({ queryKey: ["billing"] }); reload(); }} />
            </CardBody></Card>
          )}
          {can("billing.manage") && data?.payments_enabled && (
            <Card><CardHeader title="Paid plan checkout" description="Choose a plan to pay securely. Tax is shown separately on your invoice." /><CardBody className="space-y-4">
              <div className="inline-flex rounded-lg bg-slate-100 p-1 text-sm">{(["monthly", "yearly"] as const).map((c) => <button key={c} className={`rounded-md px-3 py-1.5 capitalize ${cycle === c ? "bg-white shadow-sm" : "text-slate-500"}`} onClick={() => setCycle(c)}>{c}</button>)}</div>
              <div className="grid gap-3 md:grid-cols-3">{plans.filter((p) => !p.is_enterprise).map((p) => <div key={p.id} className="rounded-xl border border-slate-200 p-4"><p className="font-semibold">{p.name}</p><p className="mt-1 text-sm text-slate-500">{inr(cycle === "monthly" ? p.monthly_price : p.yearly_price)} + GST / {cycle === "monthly" ? "month" : "year"}</p><Button className="mt-3 w-full" size="sm" loading={busy === p.code} onClick={() => void goToCheckout("/billing/checkout", { plan_code: p.code, billing_cycle: cycle })}>{p.code === sub?.plan.code ? "Continue with this plan" : `Choose ${p.name}`}</Button></div>)}</div>
              {sub && <div className="flex flex-wrap items-end gap-3 border-t border-slate-100 pt-4"><label className="text-sm text-slate-600">Add extra agents<input aria-label="Extra agents" type="number" min={1} max={100} value={extraCount} onChange={(e) => setExtraCount(Math.max(1, Math.min(100, Number(e.target.value))))} className="mt-1 block h-10 w-28 rounded-lg border border-slate-200 px-3" /></label><Button variant="secondary" loading={busy === "extra-agents"} onClick={() => void goToCheckout("/billing/extra-agents/checkout", { quantity: extraCount })}>Pay for extra agents</Button><span className="text-xs text-slate-500">Added to your plan after payment confirmation.</span></div>}
            </CardBody></Card>
          )}
          {can("billing.manage") && sub?.status === "active" && !sub.cancel_at_period_end && <Button variant="secondary" loading={busy === "cancel"} onClick={async () => { if (!window.confirm("Cancel this subscription at the end of its current billing period?")) return; setBusy("cancel"); try { await post("/billing/subscription/cancel"); toast.success("Cancellation scheduled for the end of this period."); await qc.invalidateQueries({ queryKey: ["billing"] }); await reload(); } catch (e) { toast.error(e instanceof Error ? e.message : "Cancellation couldn't be scheduled."); } finally { setBusy(""); } }}>Cancel at period end</Button>}
          <Card>
            <CardHeader title="Invoices" />
            <Table head={["Invoice", "Issued", "Amount", "Tax", "Status"]}
              empty={!invoices.length && <EmptyState icon={Receipt} title="No invoices yet" description="Invoices will appear here after your first payment." />}>
              {invoices.map((i) => <tr key={i.id}><Td className="font-medium">{i.number}</Td><Td>{dateOnly(i.issued_at)}</Td><Td>{inr(i.total)}</Td><Td>{inr(i.tax_amount)}</Td><Td><div className="flex items-center gap-2"><Badge tone={statusTone(i.status)}>{i.status}</Badge>{i.status === "issued" && can("billing.manage") && data?.payments_enabled && <Button size="sm" loading={busy === i.id} onClick={() => void goToCheckout(`/billing/invoices/${i.id}/checkout`)}>Pay</Button>}</div></Td></tr>)}
            </Table>
          </Card>
          <Card><CardHeader title="Payment history" /><Table head={["Date", "Amount", "Method", "Status"]} empty={!payments.length && <EmptyState icon={CreditCard} title="No payments yet" description="Completed payments will show here." />}>
            {payments.map((p) => <tr key={p.id}><Td>{dateOnly(p.paid_at ?? p.created_at)}</Td><Td>{inr(Number(p.amount) + Number(p.tax_amount ?? 0))}</Td><Td className="capitalize">{p.method ?? "—"}</Td><Td><Badge tone={statusTone(p.status)}>{p.status}</Badge></Td></tr>)}
          </Table></Card>
        </div>
      )}
    </>
  );
}
