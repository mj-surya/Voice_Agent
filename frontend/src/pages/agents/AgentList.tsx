import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BadgeIndianRupee, Bot, Building2, CalendarCheck, Copy, FileText, Filter, GraduationCap, Headset, MessageSquareHeart, PhoneForwarded, PhoneOutgoing, Plus, ReceiptIndianRupee, ShoppingBag, Stethoscope, Utensils } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, EmptyState, PageHeader, Skeleton, statusTone } from "@/components/ui/primitives";
import { ApiError, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AgentDetail, AgentTemplate } from "@/lib/types";
import { relative } from "@/lib/utils";
import { useAgentOptions, useAgents, useTemplates } from "./hooks";
import TestCallDialog from "../TestCallDialog";

export const TEMPLATE_ICONS: Record<string, any> = {
  headset: Headset, "badge-indian-rupee": BadgeIndianRupee, "calendar-check": CalendarCheck, filter: Filter, building: Building2,
  "building-2": Building2, stethoscope: Stethoscope, utensils: Utensils, "shopping-bag": ShoppingBag, "receipt-indian-rupee": ReceiptIndianRupee,
  "graduation-cap": GraduationCap, "message-square-heart": MessageSquareHeart, "phone-forwarded": PhoneForwarded,
};

export const syncLabel = (s: string) => ({ synced: "Published", pending: "Not published", failed: "Publish failed" } as Record<string, string>)[s] ?? s;

export function TemplateGallery({ onCreated, compact }: { onCreated: (a: AgentDetail) => void; compact?: boolean }) {
  const { data: templates, isLoading } = useTemplates();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const create = async (template_key: string | null) => {
    setBusy(template_key ?? "blank");
    try {
      const a = await post<AgentDetail>("/agents", template_key ? { template_key } : { name: "New agent" });
      qc.invalidateQueries({ queryKey: ["agents"] });
      qc.invalidateQueries({ queryKey: ["workspaces"] });
      toast.success(`"${a.name}" created.`);
      onCreated(a);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Couldn't create the agent.");
    } finally {
      setBusy(null);
    }
  };
  if (isLoading) return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  return (
    <div className={`grid gap-3 sm:grid-cols-2 ${compact ? "" : "lg:grid-cols-3"}`}>
      {templates?.map((t: AgentTemplate) => {
        const Icon = TEMPLATE_ICONS[t.icon] ?? Bot;
        return (
          <button key={t.key} type="button" disabled={!!busy} onClick={() => create(t.key)}
            className="group flex gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left transition hover:border-brand-300 hover:shadow-[var(--shadow-card)] disabled:opacity-60">
            <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-600 group-hover:bg-brand-100"><Icon className="size-5" /></span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-slate-900">{t.name}</span>
              <span className="text-[11px] font-medium uppercase tracking-wide text-brand-600">{t.category}</span>
              <span className="mt-1 block text-[13px] leading-snug text-slate-500">{busy === t.key ? "Creating…" : t.purpose}</span>
            </span>
          </button>
        );
      })}
      <button type="button" disabled={!!busy} onClick={() => create(null)}
        className="flex gap-3 rounded-xl border border-dashed border-slate-300 p-4 text-left hover:border-brand-300 disabled:opacity-60">
        <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-500"><FileText className="size-5" /></span>
        <span><span className="block text-sm font-semibold text-slate-900">Start from scratch</span>
          <span className="mt-1 block text-[13px] text-slate-500">{busy === "blank" ? "Creating…" : "Write your own instructions"}</span></span>
      </button>
    </div>
  );
}

export default function AgentList() {
  const { data, isLoading } = useAgents();
  const { data: opts } = useAgentOptions();
  const { can, workspace } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [testCallOpen, setTestCallOpen] = useState(false);
  const dup = useMutation({
    mutationFn: (id: string) => post<AgentDetail>(`/agents/${id}/duplicate`),
    onSuccess: (a) => { qc.invalidateQueries({ queryKey: ["agents"] }); toast.success("Agent duplicated."); nav(`/app/agents/${a.id}`); },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Couldn't duplicate."),
  });
  const limit = workspace?.limits?.max_agents;
  const used = data?.length ?? 0;
  const manage = can("agents.manage");
  return (
    <div className="space-y-6">
      <PageHeader title="AI Agent Studio" description="Create, test and launch AI voice agents for your business."
        badge={limit != null ? <Badge>{used} / {limit} agents</Badge> : undefined}
        actions={<div className="flex gap-2">{can("calls.place") && <Button variant="secondary" onClick={() => setTestCallOpen(true)}><PhoneOutgoing />Phone test call</Button>}
          {manage && <Button onClick={() => setOpen(true)} disabled={limit != null && used >= limit}><Plus />New agent</Button>}</div>} />
      {opts && !opts.engine_ready && <Alert tone="warning" title="Voice engine not enabled yet">You can build and save agents now. Publishing, previews and testing will work once the platform administrator enables the voice engine.</Alert>}
      {manage && limit != null && used >= limit && <Alert tone="info">You've reached your plan's agent limit. <Link className="font-medium underline" to="/app/billing">Upgrade your plan</Link> to add more.</Alert>}
      {isLoading ? <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[1, 2, 3].map((i) => <Skeleton key={i} className="h-40" />)}</div>
        : !data?.length ? (
          <Card className="p-6">
            <EmptyState icon={Bot} title="Create your first AI agent" description="Pick a template to start with sensible defaults. You can change everything afterwards." />
            {manage && <div className="mt-6"><TemplateGallery onCreated={(a) => nav(`/app/agents/${a.id}`)} /></div>}
          </Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {data.map((a) => (
              <Card key={a.id} className="flex flex-col p-5">
                <div className="flex items-start justify-between gap-2">
                  <Link to={`/app/agents/${a.id}`} className="min-w-0">
                    <h3 className="truncate font-semibold text-slate-900 hover:text-brand-700">{a.name}</h3>
                    <p className="mt-0.5 line-clamp-2 text-[13px] text-slate-500">{a.purpose || a.description || "No description"}</p>
                  </Link>
                  <Badge tone={statusTone(a.status)}>{a.status}</Badge>
                </div>
                <dl className="mt-4 grid grid-cols-2 gap-y-1.5 text-[13px]">
                  <dt className="text-slate-400">Voice</dt><dd className="truncate text-slate-700">{a.voice?.name ?? "—"}</dd>
                  <dt className="text-slate-400">Version</dt><dd className="text-slate-700">v{a.current_version}</dd>
                  <dt className="text-slate-400">Engine</dt><dd><Badge tone={a.sync_status === "synced" ? "green" : a.sync_status === "failed" ? "red" : "amber"}>{syncLabel(a.sync_status)}</Badge></dd>
                  <dt className="text-slate-400">Updated</dt><dd className="text-slate-700">{relative(a.updated_at)}</dd>
                </dl>
                <div className="mt-auto flex gap-2 pt-4">
                  <Button asChild variant="secondary" size="sm" className="flex-1"><Link to={`/app/agents/${a.id}`}>Open</Link></Button>
                  {manage && <Button variant="ghost" size="sm" onClick={() => dup.mutate(a.id)} loading={dup.isPending && dup.variables === a.id}><Copy />Duplicate</Button>}
                </div>
              </Card>
            ))}
          </div>
        )}
      <Modal open={open} onOpenChange={setOpen} size="lg" title="Choose a starting point" description="Templates come pre-filled for your business. Everything can be edited.">
        <TemplateGallery compact onCreated={(a) => { setOpen(false); nav(`/app/agents/${a.id}`); }} />
      </Modal>
      {testCallOpen && <TestCallDialog onClose={() => setTestCallOpen(false)} />}
    </div>
  );
}
