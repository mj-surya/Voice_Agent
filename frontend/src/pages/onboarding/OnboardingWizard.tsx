import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { Check, ChevronLeft, ChevronRight, Clock } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { z } from "zod";
import { Logo } from "@/components/brand/Logo";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { get, patch, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyServerErrors } from "@/lib/forms";
import type { Plan } from "@/lib/types";
import { cn, inr } from "@/lib/utils";
import { ChecksList, usePhoneSystem } from "../PhoneSystem";
import { AgentSteps, GoLive } from "./AgentSteps";

const STEPS: { key: string; title: string; help: string; soon?: boolean }[] = [
  { key: "profile", title: "Business profile", help: "Tell us about your business so your AI agents can represent it well." },
  { key: "plan", title: "Choose a plan", help: "Start with a free trial. You can change plans anytime." },
  { key: "connect", title: "Phone service", help: "Auralink manages phone numbers and call routing for your workspace." },
  { key: "agent", title: "Create your first agent", help: "Pick a ready-made template." },
  { key: "configure", title: "Configure agent", help: "Name, language, voice and greeting." },
  { key: "knowledge", title: "Add knowledge", help: "Documents, website and FAQs." },
  { key: "test", title: "Test your agent", help: "Talk to it right in your browser." },
  { key: "activate", title: "Go live", help: "Activate your agent and connect it to a business number." },
];

const TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "America/Los_Angeles", "Australia/Sydney"];
const COUNTRIES = [["IN", "India"], ["AE", "United Arab Emirates"], ["SG", "Singapore"], ["GB", "United Kingdom"], ["US", "United States"], ["AU", "Australia"]];

const profileSchema = z.object({
  name: z.string().trim().min(2, "Enter your business name"),
  industry: z.string().min(1, "Choose an industry"),
  business_email: z.string().email("Enter a valid email"),
  contact_number: z.string().trim().min(8, "Enter a contact number with country code"),
  country: z.string().length(2),
  timezone: z.string().min(1),
  website: z.string().trim().url("Enter a full URL, e.g. https://example.com").or(z.literal("")),
  description: z.string().max(2000).optional(),
});
type PF = z.infer<typeof profileSchema>;

function ProfileStep({ onDone }: { onDone: () => void }) {
  const { workspace, user } = useAuth();
  const { data: industries = [] } = useQuery({ queryKey: ["industries"], queryFn: () => get<string[]>("/meta/industries", false) });
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<PF>({
    resolver: zodResolver(profileSchema),
    values: { name: workspace?.name ?? "", industry: workspace?.industry ?? "", business_email: workspace?.business_email ?? user?.email ?? "",
      contact_number: workspace?.contact_number ?? "", country: workspace?.country ?? "IN", timezone: workspace?.timezone ?? "Asia/Kolkata",
      website: workspace?.website ?? "", description: workspace?.description ?? "" },
  });
  return (
    <form noValidate className="grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit(async (v) => {
      try { await patch("/workspace", { ...v, website: v.website || null }); onDone(); } catch (e) { applyServerErrors(e, setError); }
    })}>
      <Field label="Business name" htmlFor="name" error={errors.name?.message}><Input id="name" {...register("name")} /></Field>
      <Field label="Industry" htmlFor="industry" error={errors.industry?.message}>
        <Select id="industry" {...register("industry")}><option value="">Select…</option>{industries.map((i) => <option key={i}>{i}</option>)}</Select>
      </Field>
      <Field label="Business email" htmlFor="business_email" error={errors.business_email?.message}><Input id="business_email" type="email" {...register("business_email")} /></Field>
      <Field label="Contact number" htmlFor="contact_number" error={errors.contact_number?.message}><Input id="contact_number" placeholder="+91 98765 43210" {...register("contact_number")} /></Field>
      <Field label="Country" htmlFor="country"><Select id="country" {...register("country")}>{COUNTRIES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}</Select></Field>
      <Field label="Time zone" htmlFor="timezone" hint="Used for calling hours and reports."><Select id="timezone" {...register("timezone")}>{TIMEZONES.map((t) => <option key={t}>{t}</option>)}</Select></Field>
      <Field label="Website (optional)" htmlFor="website" error={errors.website?.message} className="sm:col-span-2"><Input id="website" placeholder="https://" {...register("website")} /></Field>
      <Field label="What does your business do? (optional)" htmlFor="description" className="sm:col-span-2" hint="A sentence or two. Your AI agents will use this as background.">
        <Textarea id="description" {...register("description")} />
      </Field>
      <div className="sm:col-span-2"><Button type="submit" loading={isSubmitting}>Save and continue<ChevronRight /></Button></div>
    </form>
  );
}

export function PlanPicker({ onDone, currentCode }: { onDone: () => void; currentCode?: string }) {
  const { data: plans = [] } = useQuery({ queryKey: ["plans"], queryFn: () => get<Plan[]>("/plans", false) });
  const [cycle, setCycle] = useState<"monthly" | "yearly">("monthly");
  const [busy, setBusy] = useState<string | null>(null);
  return (
    <div className="space-y-5">
      <div className="inline-flex rounded-lg bg-slate-100 p-1 text-sm">
        {(["monthly", "yearly"] as const).map((c) => (
          <button key={c} onClick={() => setCycle(c)} className={cn("rounded-md px-3 py-1.5 font-medium capitalize", cycle === c ? "bg-white shadow-sm" : "text-slate-500")}>
            {c}{c === "yearly" && <span className="ml-1 text-emerald-600">· 2 months free</span>}
          </button>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {plans.map((p, i) => (
          <Card key={p.code} className={cn("flex flex-col p-5", i === 1 && "ring-2 ring-brand-500")}>
            <div className="flex items-center justify-between"><h3 className="font-semibold">{p.name}</h3>{i === 1 && <Badge tone="brand">Popular</Badge>}</div>
            <p className="mt-1 text-[13px] text-slate-500">{p.description}</p>
            <p className="mt-4 text-3xl font-semibold tracking-tight">{inr(cycle === "monthly" ? p.monthly_price : p.yearly_price)}<span className="text-sm font-normal text-slate-500">/{cycle === "monthly" ? "mo" : "yr"}</span></p>
            <p className="text-xs text-slate-500">+ GST · {p.trial_days}-day free trial</p>
            <ul className="mt-4 flex-1 space-y-2 text-sm text-slate-600">{p.features.map((f) => <li key={f} className="flex gap-2"><Check className="mt-0.5 size-4 text-brand-600" />{f}</li>)}</ul>
            <Button className="mt-5" variant={i === 1 ? "primary" : "secondary"} loading={busy === p.code} disabled={currentCode === p.code}
              onClick={async () => {
                setBusy(p.code);
                try { await post("/billing/subscription", { plan_code: p.code, billing_cycle: cycle }); toast.success(`${p.name} trial started.`); onDone(); }
                catch (e) { applyServerErrors(e); } finally { setBusy(null); }
              }}>{currentCode === p.code ? "Current plan" : "Start free trial"}</Button>
          </Card>
        ))}
      </div>
      <p className="text-xs text-slate-500">No payment is taken during the trial. Online payment opens before your trial ends.</p>
    </div>
  );
}

function ConnectStep({ onDone }: { onDone: () => void }) {
  const { data, isLoading } = usePhoneSystem();
  if (isLoading) return <Skeleton className="h-48" />;
  if (data?.platform_configured && data.account?.status === "verified") {
    return <div className="space-y-4"><Alert tone="success" title="Phone service is ready">Auralink manages phone numbers and call routing for this workspace.</Alert><ChecksList checks={data.account.checks} />
      <Button onClick={onDone}>Continue<ChevronRight /></Button></div>;
  }
  return <Alert tone="warning" title="Phone service is not ready yet">Auralink will enable number purchasing and calls when the managed service is ready. <Link className="underline" to="/app/connections">View service status</Link></Alert>;
}

export default function OnboardingWizard() {
  const { workspace, reload, can } = useAuth();
  const nav = useNavigate();
  const done = new Set(workspace?.onboarding.completed_steps ?? []);
  const firstOpen = STEPS.findIndex((s) => !done.has(s.key) && !s.soon);
  const [idx, setIdx] = useState(Math.max(0, firstOpen));
  const step = STEPS[idx];

  const complete = async (key: string) => {
    try { await patch("/workspace/onboarding", { complete_step: key }); await reload(); } catch (e) { applyServerErrors(e); return; }
    setIdx((i) => Math.min(i + 1, STEPS.length - 1));
  };

  if (!can("workspace.manage")) {
    return <div className="grid min-h-screen place-items-center p-6"><Alert tone="info">Setup is handled by your workspace owner. <Link to="/app" className="underline">Go to dashboard</Link></Alert></div>;
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-4">
        <Logo />
        <Button variant="ghost" size="sm" onClick={() => nav("/app")}>Finish later</Button>
      </header>
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 lg:grid-cols-[260px_1fr]">
        <ol className="space-y-1" aria-label="Setup steps">
          {STEPS.map((s, i) => {
            const isDone = done.has(s.key);
            return (
              <li key={s.key}>
                <button onClick={() => setIdx(i)} className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm", i === idx ? "bg-white shadow-sm ring-1 ring-slate-200" : "hover:bg-white/60")}>
                  <span className={cn("grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold",
                    isDone ? "bg-emerald-500 text-white" : i === idx ? "brand-gradient text-white" : "bg-slate-200 text-slate-600")}>
                    {isDone ? <Check className="size-3.5" /> : i + 1}
                  </span>
                  <span className={cn("flex-1", s.soon && "text-slate-400")}>{s.title}</span>
                  {s.soon && <Clock className="size-3.5 text-slate-400" />}
                </button>
              </li>
            );
          })}
        </ol>
        <Card className="p-6 sm:p-8">
          <p className="text-xs font-semibold uppercase tracking-wider text-brand-600">Step {idx + 1} of {STEPS.length}</p>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">{step.title}</h1>
          <p className="mt-1 mb-6 text-sm text-slate-500">{step.help}</p>
          {step.key === "profile" && <ProfileStep onDone={() => complete("profile")} />}
          {step.key === "plan" && <PlanPicker onDone={() => complete("plan")} />}
          {step.key === "connect" && <ConnectStep onDone={() => complete("connect")} />}
          {["agent", "configure", "knowledge", "test"].includes(step.key) && <AgentSteps step={step.key as "agent"} done={done.has(step.key)} onDone={() => complete(step.key)} />}
          {step.key === "activate" && <GoLive done={done.has("activate")} onDone={async () => { await complete("activate"); nav("/app"); }} />}
          {step.soon && (
            <Alert tone="info" title="Arriving in an upcoming release">
              This step isn't available yet, so it can't be completed today. Your progress is saved — we'll bring you back here when it's ready.
            </Alert>
          )}
          <div className="mt-8 flex justify-between border-t border-slate-100 pt-5">
            <Button variant="ghost" disabled={idx === 0} onClick={() => setIdx(idx - 1)}><ChevronLeft />Back</Button>
            {idx < STEPS.length - 1 ? <Button variant="secondary" onClick={() => setIdx(idx + 1)}>Skip for now<ChevronRight /></Button>
              : <Button onClick={() => nav("/app")}>Go to dashboard</Button>}
          </div>
        </Card>
      </div>
    </div>
  );
}
