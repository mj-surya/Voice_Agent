import { useQuery } from "@tanstack/react-query";
import { Clock } from "lucide-react";
import { Badge, Card, PageHeader } from "@/components/ui/primitives";
import { get } from "@/lib/api";
import type { Capability } from "@/lib/types";

/** Honest placeholder for modules not yet built: shows live status from the capability registry. */
export default function ComingSoon({ title, capability, description, bullets }: { title: string; capability: string; description: string; bullets: string[] }) {
  const { data } = useQuery({ queryKey: ["capabilities"], queryFn: () => get<Record<string, Capability>>("/capabilities") });
  const cap = data?.[capability];
  return (
    <>
      <PageHeader title={title} badge={<Badge tone="neutral"><Clock className="size-3" />Not available yet</Badge>} />
      <Card className="overflow-hidden">
        <div className="brand-mesh px-8 py-10 text-white">
          <p className="text-xs font-semibold uppercase tracking-wider text-violet-200">Upcoming release</p>
          <h2 className="mt-2 max-w-xl text-2xl font-semibold tracking-tight">{description}</h2>
        </div>
        <div className="grid gap-6 p-8 md:grid-cols-[1fr_280px]">
          <ul className="grid gap-3 sm:grid-cols-2">{bullets.map((b) => <li key={b} className="flex gap-2 text-sm text-slate-600"><span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brand-500" />{b}</li>)}</ul>
          <div className="rounded-xl bg-slate-50 p-4 text-sm ring-1 ring-slate-200">
            <p className="font-medium text-slate-800">Status</p>
            <p className="mt-1 text-slate-600">{cap?.note || "This module isn't part of the current release. Nothing on this page performs actions yet."}</p>
          </div>
        </div>
      </Card>
    </>
  );
}
