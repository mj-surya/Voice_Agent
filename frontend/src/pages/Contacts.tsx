import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Plus, Search, ShieldOff, Trash2, UserRound } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, EmptyState, Input, PageHeader, Select, Skeleton, Table, Td } from "@/components/ui/primitives";
import { ApiError, del, get, patch, post, upload } from "@/lib/api";

type Contact = { id: string; first_name?: string; last_name?: string; phone_e164: string; email?: string; company?: string;
  status: string; opt_out: boolean; consent_at?: string; consent_source?: string; notes?: string; tags: string[] };
type Page = { items: Contact[]; total: number };
type Suppression = { id: string; phone_e164: string; reason?: string; created_at: string };
const statuses = ["new", "contacted", "interested", "follow_up", "converted", "not_interested", "invalid", "do_not_contact"];
const message = (e: unknown, fallback: string) => toast.error(e instanceof ApiError ? e.message : fallback);

export default function Contacts() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<"new" | "import" | "dnc" | null>(null);
  const [editing, setEditing] = useState<Contact | null>(null);
  const params = new URLSearchParams({ limit: "200" });
  if (q.trim()) params.set("q", q.trim());
  if (status) params.set("status", status);
  const { data, isLoading, error } = useQuery({ queryKey: ["contacts", q, status], queryFn: () => get<Page>(`/contacts?${params}`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["contacts"] }); qc.invalidateQueries({ queryKey: ["suppressions"] }); };
  const items = data?.items ?? [];

  return <div className="space-y-6">
    <PageHeader title="Leads & contacts" description="Keep contact details, consent and opt-out requests together."
      badge={<Badge>{data?.total ?? 0} contacts</Badge>}
      actions={<><Button variant="secondary" onClick={() => setOpen("dnc")}><ShieldOff />Do-not-call list</Button>
        <Button variant="secondary" onClick={() => setOpen("import")}><FileUp />Import</Button>
        <Button onClick={() => setOpen("new")}><Plus />Add contact</Button></>} />
    <Card className="p-4">
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className="relative flex-1"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
          <Input className="pl-9" aria-label="Search contacts" placeholder="Search name, number, email or company" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Select aria-label="Filter by status" className="sm:w-52" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>{statuses.map((s) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}
        </Select>
      </div>
    </Card>
    {isLoading ? <Skeleton className="h-64" /> : error ? <Alert tone="error">{error instanceof ApiError ? error.message : "Couldn't load contacts."}</Alert>
      : !items.length ? <Card><EmptyState icon={UserRound} title="No contacts yet" description="Add a contact or import a CSV or XLSX file to start a safeguarded campaign." /></Card>
      : <Card><Table head={["Contact", "Phone", "Status", "Consent", "Tags", ""]}>
        {items.map((c) => <tr key={c.id} className="border-t border-slate-100">
          <Td><p className="font-medium text-slate-900">{[c.first_name, c.last_name].filter(Boolean).join(" ") || "Unnamed contact"}</p>
            <p className="text-xs text-slate-500">{c.company || c.email || ""}</p></Td>
          <Td>{c.phone_e164}</Td><Td><Badge tone={c.opt_out ? "red" : "neutral"}>{c.opt_out ? "Do not call" : c.status.replaceAll("_", " ")}</Badge></Td>
          <Td>{c.consent_at ? <><span>{c.consent_source}</span><p className="text-xs text-slate-400">{new Date(c.consent_at).toLocaleDateString()}</p></> : <span className="text-slate-400">Not recorded</span>}</Td>
          <Td><div className="flex max-w-48 flex-wrap gap-1">{c.tags.map((t) => <Badge key={t}>{t}</Badge>)}</div></Td>
          <Td className="whitespace-nowrap text-right">
            {!c.opt_out && <Confirm danger trigger={<Button size="icon" variant="ghost" aria-label={`Opt out ${c.phone_e164}`}><ShieldOff /></Button>}
              title="Add this contact to do-not-call?" description="Future campaign and manual calls to this number will be blocked."
              confirmLabel="Opt out" onConfirm={async () => { try { await post(`/contacts/${c.id}/opt-out`, { reason: "Workspace marked do-not-call" }); refresh(); toast.success("Contact added to the do-not-call list."); } catch (e) { message(e, "Couldn't update this contact."); } }} />}
            <Button size="sm" variant="ghost" onClick={() => setEditing(c)}>Edit</Button>
            <Confirm danger trigger={<Button size="icon" variant="ghost" aria-label={`Delete ${c.phone_e164}`}><Trash2 /></Button>}
              title="Delete this contact?" description="The contact will be removed from any campaign audiences."
              confirmLabel="Delete" onConfirm={async () => { try { await del(`/contacts/${c.id}`); refresh(); toast.success("Contact deleted."); } catch (e) { message(e, "Couldn't delete this contact."); } }} />
          </Td>
        </tr>)}
      </Table></Card>}
    {open === "new" && <ContactDialog onClose={() => setOpen(null)} onSaved={refresh} />}
    {editing && <ContactDialog contact={editing} onClose={() => setEditing(null)} onSaved={refresh} />}
    {open === "import" && <ImportDialog onClose={() => setOpen(null)} onDone={refresh} />}
    {open === "dnc" && <DncDialog onClose={() => setOpen(null)} onDone={refresh} />}
  </div>;
}

function ContactDialog({ contact, onClose, onSaved }: { contact?: Contact; onClose: () => void; onSaved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [first, setFirst] = useState(contact?.first_name ?? "");
  const [last, setLast] = useState(contact?.last_name ?? "");
  const [phone, setPhone] = useState(contact?.phone_e164 ?? "");
  const [email, setEmail] = useState(contact?.email ?? "");
  const [company, setCompany] = useState(contact?.company ?? "");
  const [status, setStatus] = useState(contact?.status ?? "new");
  const [tags, setTags] = useState(contact?.tags.join(", ") ?? "");
  const [consent, setConsent] = useState(contact?.consent_source ?? "");
  const [notes, setNotes] = useState(contact?.notes ?? "");
  return <Modal open onOpenChange={(v) => !v && onClose()} title={contact ? "Edit contact" : "Add contact"}
    description="Consent is optional for storage; campaign calling requires a recorded consent source and date."
    footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={async () => {
      setBusy(true);
      const body: any = { first_name: first, last_name: last, phone_e164: phone, email: email || null, company, status,
        tags: tags.split(",").map((t) => t.trim()).filter(Boolean), consent_source: consent || null,
        consent_at: consent ? (contact?.consent_at || new Date().toISOString()) : null, notes };
      try { if (contact) await patch(`/contacts/${contact.id}`, body); else await post("/contacts", body); onSaved(); onClose(); toast.success(contact ? "Contact updated." : "Contact added."); }
      catch (e) { message(e, "Couldn't save this contact."); } finally { setBusy(false); }
    }}>{contact ? "Save changes" : "Add contact"}</Button></>}>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="space-y-1 text-xs font-medium text-slate-600">First name<Input value={first} onChange={(e) => setFirst(e.target.value)} /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">Last name<Input value={last} onChange={(e) => setLast(e.target.value)} /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">Phone number<Input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">Email<Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">Company<Input value={company} onChange={(e) => setCompany(e.target.value)} /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600">Status<Select value={status} onChange={(e) => setStatus(e.target.value)}>{statuses.map((s) => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</Select></label>
      <label className="space-y-1 text-xs font-medium text-slate-600 sm:col-span-2">Tags, comma separated<Input value={tags} onChange={(e) => setTags(e.target.value)} /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600 sm:col-span-2">Consent source (records today's date)<Input value={consent} onChange={(e) => setConsent(e.target.value)} placeholder="Web form, signed form, etc." /></label>
      <label className="space-y-1 text-xs font-medium text-slate-600 sm:col-span-2">Notes<textarea className="min-h-20 w-full rounded-lg border border-slate-200 p-2 text-sm" value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
    </div>
  </Modal>;
}

function ImportDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [headers, setHeaders] = useState<string[]>([]);
  const [rows, setRows] = useState(0);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const names = ["phone_e164", "first_name", "last_name", "email", "company", "status", "consent_source", "consent_at", "tags", "notes"];
  const preview = async (selected: File) => {
    setFile(selected); setBusy(true); setResult(null);
    const form = new FormData(); form.append("file", selected);
    try {
      const data = await upload<{ headers: string[]; rows: number }>("/contacts/import/preview", form);
      setHeaders(data.headers); setRows(data.rows);
      const lower = (h: string) => h.trim().toLowerCase().replaceAll(" ", "_");
      const found: Record<string, string> = {};
      for (const field of names) {
        const aliases = field === "phone_e164" ? ["phone_e164", "phone", "phone_number", "mobile", "mobile_number"] : [field];
        const match = data.headers.find((h) => aliases.includes(lower(h)));
        if (match) found[field] = match;
      }
      setMapping(found);
    } catch (e) { message(e, "Couldn't read this file."); setHeaders([]); } finally { setBusy(false); }
  };
  return <Modal open onOpenChange={(v) => !v && onClose()} title="Import contacts" description="Choose a CSV or XLSX file, then map its columns. Up to 5,000 rows per import."
    footer={<><Button variant="secondary" onClick={onClose}>Close</Button>{!result && <Button loading={busy} disabled={!file || !mapping.phone_e164} onClick={async () => {
      if (!file) return; setBusy(true); const form = new FormData(); form.append("file", file); form.append("mapping", JSON.stringify(mapping));
      try { const data = await upload<any>("/contacts/import", form); setResult(data); onDone(); toast.success(`${data.created} contact(s) imported.`); }
      catch (e) { message(e, "Couldn't import contacts."); } finally { setBusy(false); }
    }}>Import {rows} rows</Button>}</>}>
    <div className="space-y-4">
      <Input aria-label="Contact import file" type="file" accept=".csv,.xlsx" onChange={(e) => { const f = e.target.files?.[0]; if (f) void preview(f); }} />
      {result ? <Alert tone="info" title="Import finished">Added {result.created}, skipped {result.duplicates} duplicates and found {result.invalid} invalid rows.</Alert>
        : headers.length > 0 && <><p className="text-sm text-slate-600">Found {rows} rows. Select a source column for each field.</p>
          <div className="grid gap-3 sm:grid-cols-2">{names.map((field) => <label key={field} className="space-y-1 text-xs font-medium text-slate-600">{field.replaceAll("_", " ")}{field === "phone_e164" && <span className="text-rose-600"> *</span>}
            <Select aria-label={`Map ${field}`} value={mapping[field] ?? ""} onChange={(e) => setMapping({ ...mapping, [field]: e.target.value })}>
              <option value="">Skip</option>{headers.map((h) => <option key={h} value={h}>{h}</option>)}
            </Select></label>)}</div></>}
    </div>
  </Modal>;
}

function DncDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const qc = useQueryClient();
  const [phone, setPhone] = useState(""); const [reason, setReason] = useState("");
  const { data = [], isLoading } = useQuery({ queryKey: ["suppressions"], queryFn: () => get<Suppression[]>("/contacts/suppressions") });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["suppressions"] }); onDone(); };
  return <Modal open onOpenChange={(v) => !v && onClose()} title="Do-not-call list" description="Every listed number is blocked from manual calls and campaigns."
    footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
    <div className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
        <Input aria-label="Number to suppress" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+91 98765 43210" />
        <Input aria-label="Suppression reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional)" />
        <Button onClick={async () => { try { await post("/contacts/suppressions", { phone_e164: phone, reason: reason || null }); setPhone(""); setReason(""); refresh(); toast.success("Number added."); } catch (e) { message(e, "Couldn't add this number."); } }}>Add number</Button>
      </div>
      {isLoading ? <Skeleton className="h-20" /> : !data.length ? <p className="py-3 text-sm text-slate-500">No numbers are on the list.</p> : <ul className="divide-y divide-slate-100">{data.map((s) => <li key={s.id} className="flex items-center gap-3 py-2 text-sm"><span className="flex-1 font-medium">{s.phone_e164}<span className="ml-2 text-xs font-normal text-slate-500">{s.reason}</span></span>
        <Confirm danger trigger={<Button size="sm" variant="ghost">Remove</Button>} title="Remove this number?" description="Calls will be allowed again unless the contact remains opted out." confirmLabel="Remove" onConfirm={async () => { try { await del(`/contacts/suppressions/${s.id}`); refresh(); } catch (e) { message(e, "Couldn't remove this number."); } }} />
      </li>)}</ul>}
    </div>
  </Modal>;
}
