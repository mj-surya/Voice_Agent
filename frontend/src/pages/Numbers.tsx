import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PhoneCall, PhoneOutgoing, Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, EmptyState, Field, Input, PageHeader, Select, Skeleton, Table, Td } from "@/components/ui/primitives";
import { ApiError, del, get, post, put } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AvailableNumber, PhoneNumberItem } from "@/lib/types";
import { relative } from "@/lib/utils";
import { useAgents } from "./agents/hooks";
import TestCallDialog from "./TestCallDialog";

type NumberList = { items: PhoneNumberItem[]; routing: { phone_system_connected: boolean; flow_configured: boolean } };
const routingLabel = { ready: "Connected to AI", failed: "Routing failed", not_configured: "Not routed" } as const;
const err = (e: unknown, fallback: string) => toast.error(e instanceof ApiError ? e.message : fallback);

export const useNumbers = () => useQuery({ queryKey: ["numbers"], queryFn: () => get<NumberList>("/numbers") });

export default function Numbers() {
  const { data, isLoading } = useNumbers();
  const { can, workspace } = useAuth();
  const manage = can("numbers.manage");
  const [purchaseOpen, setPurchaseOpen] = useState(false);
  const [callFrom, setCallFrom] = useState<PhoneNumberItem | null>(null);
  const limit = workspace?.limits?.max_numbers;
  const used = data?.items.length ?? 0;
  const serviceReady = Boolean(data?.routing.phone_system_connected && data.routing.flow_configured);

  return (
    <div className="space-y-6">
      <PageHeader title="Phone numbers" description="Buy numbers in Auralink and choose which AI agent answers and places calls from them."
        badge={limit != null ? <Badge>{used} / {limit} numbers</Badge> : undefined}
        actions={manage && <Button onClick={() => setPurchaseOpen(true)} disabled={!serviceReady || (limit != null && used >= limit)}><Plus />Buy phone number</Button>} />
      {data && !serviceReady && <Alert tone="warning" title="Phone service is not ready yet">Auralink will enable number purchasing and calls when the managed phone service is ready.</Alert>}
      {data && serviceReady && limit === 0 && <Alert tone="warning" title="Your current plan doesn’t include phone numbers">
        Choose a plan with phone numbers in <Link to="/app/billing" className="font-medium underline">Usage &amp; billing</Link> to purchase a number.
      </Alert>}
      {data && serviceReady && limit != null && limit > 0 && used >= limit && <Alert tone="warning" title="Phone number limit reached">
        Your plan allows {limit} phone number{limit === 1 ? "" : "s"}. Open <Link to="/app/billing" className="font-medium underline">Usage &amp; billing</Link> to upgrade your limit.
      </Alert>}
      {isLoading ? <Skeleton className="h-60" /> : !data?.items.length ? (
        <Card><EmptyState icon={PhoneCall} title="No phone numbers yet" description="Search available numbers, purchase one in Auralink, then assign it to an active AI agent." /></Card>
      ) : (
        <Card><Table head={["Number", "AI agent", "Routing", "Status", ""]}>
          {data.items.map((n) => <NumberRow key={n.id} n={n} manage={manage} canCall={can("calls.place")} onCall={() => setCallFrom(n)} />)}
        </Table></Card>
      )}
      {purchaseOpen && <PurchaseDialog onClose={() => setPurchaseOpen(false)} />}
      {callFrom && <TestCallDialog fromNumberId={callFrom.id} fromNumberLabel={callFrom.number} agentId={callFrom.agent?.id} onClose={() => setCallFrom(null)} />}
    </div>
  );
}

function NumberRow({ n, manage, canCall, onCall }: { n: PhoneNumberItem; manage: boolean; canCall: boolean; onCall: () => void }) {
  const qc = useQueryClient();
  const { data: agents } = useAgents();
  const [busy, setBusy] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["numbers"] });
  const assign = async (agent_id: string) => {
    setBusy(true);
    try {
      const result = await put<PhoneNumberItem>(`/numbers/${n.id}/agent`, { agent_id: agent_id || null, direction: "both" });
      refresh();
      if (result.routing_status === "ready" || !agent_id) toast.success(agent_id ? `${result.agent?.name} now handles ${result.number}.` : "Agent removed.");
      else toast.warning(result.routing_error ?? "Saved, but calls are not routed yet.");
    } catch (e) { err(e, "Could not assign this agent."); } finally { setBusy(false); }
  };
  const active = agents?.filter((a) => a.status === "active") ?? [];
  return (
    <tr className="border-t border-slate-100">
      <Td><p className="font-medium text-slate-900">{n.number}</p><p className="text-xs text-slate-500">{n.label ?? ""}</p>
        {n.monthly_rental_cost && <p className="text-xs text-slate-500">{n.cost_currency} {n.monthly_rental_cost} monthly rental</p>}</Td>
      <Td>{manage ? (
        <Select aria-label={`Agent for ${n.number}`} value={n.agent?.id ?? ""} disabled={busy} onChange={(e) => assign(e.target.value)} className="h-9 w-48">
          <option value="">{active.length ? "No agent" : "No active agents"}</option>
          {n.agent && !active.some((a) => a.id === n.agent!.id) && <option value={n.agent.id}>{n.agent.name} (inactive)</option>}
          {active.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </Select>
      ) : n.agent?.name ?? "None"}</Td>
      <Td><Badge tone={n.routing_status === "ready" ? "green" : n.routing_status === "failed" ? "red" : "amber"}>{routingLabel[n.routing_status]}</Badge>
        {n.routing_error && <p className="mt-1 max-w-xs text-xs text-slate-500">{n.routing_error}</p>}</Td>
      <Td><Badge tone={n.status === "active" ? "green" : "neutral"}>{n.status === "active" ? "Live" : "Not live"}</Badge>
        {n.last_synced_at && <p className="mt-1 text-xs text-slate-400">checked {relative(n.last_synced_at)}</p>}</Td>
      <Td className="whitespace-nowrap text-right">
        {canCall && n.status === "active" && n.can_outbound && <Button size="sm" variant="secondary" onClick={onCall}><PhoneOutgoing />Test call</Button>}
        {manage && <Button size="icon" variant="ghost" aria-label={`Re-check ${n.number}`} onClick={async () => { try { await post(`/numbers/${n.id}/sync`); refresh(); } catch (e) { err(e, "Could not re-check this number."); } }}><RefreshCw /></Button>}
        {manage && <Confirm danger trigger={<Button size="icon" variant="ghost" aria-label={`Release ${n.number}`}><Trash2 /></Button>} title={`Release ${n.number}?`}
          description="Release this rented number and stop using it in Auralink. Provider rental will end, and the number may later go to another workspace." confirmLabel="Release number"
          onConfirm={async () => { try { await del(`/numbers/${n.id}`); refresh(); toast.success("Number released from Auralink."); } catch (e) { err(e, "Could not release this number."); } }} />}
      </Td>
    </tr>
  );
}

function PurchaseDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [country, setCountry] = useState("IN");
  const [numberType, setNumberType] = useState("Landline");
  const [region, setRegion] = useState("");
  const [contains, setContains] = useState("");
  const [results, setResults] = useState<AvailableNumber[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const search = async () => {
    setSearching(true);
    setError(null);
    try {
      const params = new URLSearchParams({ country, number_type: numberType });
      if (region) params.set("region", region);
      if (contains) params.set("contains", contains);
      setResults(await get<AvailableNumber[]>(`/numbers/available?${params.toString()}`));
    } catch (e) { setResults(null); setError(e instanceof Error ? e.message : "Could not search available numbers."); }
    finally { setSearching(false); }
  };

  const buy = async (number: AvailableNumber) => {
    setBusy(true);
    setError(null);
    try {
      const result = await post<PhoneNumberItem>("/numbers/purchase", {
        number: number.number, country, number_type: numberType, region: region || null, label: number.label,
      });
      await qc.invalidateQueries({ queryKey: ["numbers"] });
      await qc.invalidateQueries({ queryKey: ["workspaces"] });
      toast.success(`${result.number} was purchased. Assign an active agent to use it.`);
      onClose();
    } catch (e) { setError(e instanceof Error ? e.message : "Could not purchase this number."); }
    finally { setBusy(false); }
  };

  return (
    <Modal open onOpenChange={(open) => !open && onClose()} title="Buy a phone number" description="Search available numbers. Provider charges are shown before you confirm a purchase."
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Country code" htmlFor="number-country"><Input id="number-country" value={country} onChange={(e) => setCountry(e.target.value.toUpperCase().slice(0, 2))} placeholder="IN" maxLength={2} /></Field>
        <Field label="Number type" htmlFor="number-type"><Select id="number-type" value={numberType} onChange={(e) => setNumberType(e.target.value)}><option value="Landline">Landline</option><option value="Mobile">Mobile</option><option value="TollFree">Toll-free</option></Select></Field>
        <Field label="Region or circle (optional)" htmlFor="number-region"><Input id="number-region" value={region} onChange={(e) => setRegion(e.target.value.toUpperCase())} placeholder="KA, DL, MH" /></Field>
        <Field label="Contains (optional)" htmlFor="number-contains"><Input id="number-contains" value={contains} onChange={(e) => setContains(e.target.value)} placeholder="Number digits" /></Field>
      </div>
      <Button className="mt-4" loading={searching} onClick={() => void search()}><Search />Search numbers</Button>
      {error && <Alert tone="error" className="mt-4">{error}</Alert>}
      {results && !results.length && <p className="py-6 text-center text-sm text-slate-500">No numbers match these filters. Try another type or region.</p>}
      {results && results.length > 0 && <ul className="mt-4 max-h-80 space-y-2 overflow-y-auto">
        {results.map((number) => <li key={number.number} className="flex items-center gap-3 rounded-lg border border-slate-200 p-3">
          <div className="min-w-0 flex-1"><p className="font-medium">{number.number}</p><p className="text-xs text-slate-500">{number.label || number.region || number.country} / {number.number_type}</p>
            <p className="mt-1 text-xs text-slate-500">{number.one_time_price != null ? `${number.currency} ${number.one_time_price} one-time / ` : ""}{number.rental_price != null ? `${number.currency} ${number.rental_price} monthly` : "Provider rental charges apply"}</p></div>
          <Confirm trigger={<Button size="sm" disabled={!number.voice || busy}>{busy ? "Purchasing..." : "Buy"}</Button>}
            title={`Buy ${number.number}?`} description={`${number.one_time_price != null ? `One-time charge: ${number.currency} ${number.one_time_price}. ` : ""}${number.rental_price != null ? `Monthly rental: ${number.currency} ${number.rental_price}.` : "Provider rental charges apply."}`}
            confirmLabel="Purchase number" onConfirm={() => buy(number)} />
        </li>)}
      </ul>}
    </Modal>
  );
}
