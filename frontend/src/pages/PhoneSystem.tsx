import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw, ShieldCheck, TriangleAlert, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, CardBody, CardHeader, PageHeader, Skeleton, statusTone } from "@/components/ui/primitives";
import { get, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Check, PhoneSystem as PhoneSystemType } from "@/lib/types";
import { relative } from "@/lib/utils";

type PhoneSystemResponse = { account: PhoneSystemType | null; platform_configured: boolean };

const icon = {
  pass: <CheckCircle2 className="size-5 text-emerald-500" />,
  warn: <TriangleAlert className="size-5 text-amber-500" />,
  fail: <XCircle className="size-5 text-rose-500" />,
  manual: <TriangleAlert className="size-5 text-amber-500" />,
};

export function ChecksList({ checks }: { checks: Check[] }) {
  return (
    <ul className="divide-y divide-slate-100">
      {checks.map((c) => (
        <li key={c.key} className="flex gap-3 py-3">
          {icon[c.status]}
          <div><p className="text-sm font-medium text-slate-800">{c.label}</p>
            {c.message && <p className="mt-0.5 text-[13px] text-slate-500">{c.message}</p>}</div>
        </li>
      ))}
    </ul>
  );
}

export function usePhoneSystem() {
  return useQuery({ queryKey: ["phone-system"], queryFn: () => get<PhoneSystemResponse>("/connections/phone-system") });
}

export default function Connections() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const { data, isLoading } = usePhoneSystem();
  const account = data?.account;
  const recheck = useMutation({
    mutationFn: () => post<PhoneSystemResponse>("/connections/phone-system/recheck"),
    onSuccess: (r) => { qc.setQueryData(["phone-system"], r); toast.success("Phone service re-checked."); },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Could not check the phone service."),
  });

  return (
    <>
      <PageHeader title="Phone service" description="Auralink manages number purchasing and call routing for your workspace." />
      {isLoading ? <Skeleton className="h-64" /> : !data?.platform_configured ? (
        <Alert tone="warning" title="Phone service is unavailable">Auralink's phone service is not configured yet. Number purchasing and calls will become available when the service is ready.</Alert>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1.4fr_1fr]">
          <Card>
            <CardHeader title={<span className="flex items-center gap-2"><ShieldCheck className="size-4 text-brand-600" />Auralink phone service</span>}
              description={account ? `Region: ${account.region} | Last checked ${relative(account.last_checked_at)}` : "Managed for your workspace"}
              action={account && <Badge tone={statusTone(account.status)}>{account.status === "verified" ? "Ready" : account.status}</Badge>} />
            <CardBody>
              {account?.status_message && <Alert tone="warning" className="mb-4">{account.status_message}</Alert>}
              {account?.checks?.length ? <ChecksList checks={account.checks} /> : <p className="text-sm text-slate-500">The service is checking its status.</p>}
              {can("connections.manage") && account && <div className="mt-4 border-t border-slate-100 pt-4">
                <Button variant="secondary" size="sm" loading={recheck.isPending} onClick={() => recheck.mutate()}><RefreshCw />Re-check service</Button>
              </div>}
            </CardBody>
          </Card>
          <Card><CardBody>
            <p className="text-sm font-medium text-slate-800">Manage numbers in Auralink</p>
            <p className="mt-1 text-sm text-slate-500">Search provider inventory, purchase a number, and assign it to an active agent from the Phone numbers page.</p>
          </CardBody></Card>
        </div>
      )}
    </>
  );
}
