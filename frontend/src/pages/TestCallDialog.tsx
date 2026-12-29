import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PhoneOutgoing } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { Alert, Field, Input, Select } from "@/components/ui/primitives";
import { ApiError, get, post } from "@/lib/api";
import { useAgents } from "./agents/hooks";
import type { PhoneNumberItem, TestCallSource } from "@/lib/types";

/** Place a real outbound call from a routed business number to the user's own phone. */
export default function TestCallDialog({ fromNumberId, fromNumberLabel, agentId, onClose }: { fromNumberId?: string; fromNumberLabel?: string; agentId?: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: agents, isLoading: agentsLoading, isError: agentsFailed } = useAgents();
  const { data: numbers, isLoading: numbersLoading, isError: numbersFailed } = useQuery({
    queryKey: ["numbers"],
    queryFn: () => get<{ items: PhoneNumberItem[]; test_call_source?: TestCallSource | null; test_call_source_error?: string | null }>("/numbers"),
    enabled: !fromNumberId,
  });
  const [agent, setAgent] = useState(agentId ?? "");
  const [fromNumber, setFromNumber] = useState(fromNumberId ?? "");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [placed, setPlaced] = useState<string | null>(null);
  const selectedAgent = agents?.find((item) => item.id === agent);
  const callingNumbers = numbers?.items.filter((n) => n.routing_status === "ready" && n.can_outbound) ?? [];
  const trialSource = numbers?.test_call_source ?? null;
  useEffect(() => {
    if (!fromNumberId && !fromNumber) {
      if (callingNumbers.length) setFromNumber(callingNumbers[0].id);
      else if (trialSource) setFromNumber(trialSource.id);
    }
  }, [fromNumberId, fromNumber, callingNumbers, trialSource]);
  const valid = /^\+?[0-9 ()-]{10,18}$/.test(to.trim()) && !!agent && !!(fromNumberId || fromNumber);
  const call = async () => {
    setBusy(true); setError(null);
    try {
      const r = await post<{ message: string }>("/calls/test", { number_id: fromNumberId ?? fromNumber, agent_id: agent, to_number: to.trim() });
      setPlaced(r.message);
      qc.invalidateQueries({ queryKey: ["conversations"] });
      toast.success("Calling now…");
    } catch (e) { setError(e instanceof ApiError ? e.message : "Couldn't place the call."); } finally { setBusy(false); }
  };
  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title="Place a test call" description="Your AI agent will call the number you enter. Real call charges apply."
      footer={placed ? <Button onClick={onClose}>Done</Button> : <><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={call} loading={busy} disabled={!valid}><PhoneOutgoing />Call now</Button></>}>
      {placed ? <Alert tone="success" title="Call started">{placed} <Link to="/app/conversations" className="font-medium underline" onClick={onClose}>Open Conversations</Link></Alert> : (
        <div className="space-y-4">
          {error && <Alert tone="error">{error}</Alert>}
          <Field label="Agent" htmlFor="tc-agent">
            <Select id="tc-agent" value={agent} onChange={(e) => setAgent(e.target.value)}>
              <option value="">Choose an agent</option>
              {agents?.map((a) => <option key={a.id} value={a.id}>{a.name} ({a.status})</option>)}
            </Select>
          </Field>
          {agentsLoading && <p className="text-xs text-slate-500">Loading agents…</p>}
          {agentsFailed && <Alert tone="error">Couldn’t load your agents. Refresh this page and try again.</Alert>}
          {!agentsLoading && !agentsFailed && !agents?.length && <Alert tone="info">Create an agent before placing a test call.</Alert>}
          {selectedAgent && !selectedAgent.voice && <Alert tone="info">This agent has no default voice yet. A usable voice from your library will be assigned automatically for this test.</Alert>}
          {fromNumberId ? <Field label="Calling from" htmlFor="tc-from-fixed">
            <Input id="tc-from-fixed" value={fromNumberLabel ?? "Selected business number"} disabled />
          </Field> : <Field label="Calling from" htmlFor="tc-from">
            <Select id="tc-from" value={fromNumber} onChange={(e) => setFromNumber(e.target.value)}>
              <option value="">{numbersLoading ? "Loading calling numbers…" : numbersFailed ? "Couldn’t load calling numbers" : callingNumbers.length || trialSource ? "Choose a calling number" : "No live outbound numbers"}</option>
              {callingNumbers.map((n) => <option key={n.id} value={n.id}>{n.number}</option>)}
              {trialSource && <option value={trialSource.id}>{trialSource.label} · {trialSource.number}</option>}
            </Select>
          </Field>}
          {!fromNumberId && numbersFailed && <Alert tone="error">Couldn’t check your calling numbers. Refresh the page and try again.</Alert>}
          {!fromNumberId && !numbersLoading && !numbersFailed && !callingNumbers.length && !trialSource && <Alert tone="warning">{numbers?.test_call_source_error ? `Trial caller ID unavailable: ${numbers.test_call_source_error}` : <>Buy and activate an outbound phone number before placing a test call. <Link to="/app/numbers" className="font-medium underline">Open phone numbers</Link></>}</Alert>}
          {!fromNumberId && fromNumber === trialSource?.id && <Alert tone="info">Trial calls use the shared trial caller ID. Trial accounts can call only verified numbers and need available call credits.</Alert>}
          <Field label="Number to call" htmlFor="tc-to" hint="Use your own phone. Include the country code, e.g. +91 98765 43210.">
            <Input id="tc-to" type="tel" value={to} onChange={(e) => setTo(e.target.value)} placeholder="+91 98765 43210" autoComplete="tel" />
          </Field>
        </div>
      )}
    </Modal>
  );
}
