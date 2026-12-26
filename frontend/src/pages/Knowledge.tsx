import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, FileText, Globe, HelpCircle, Plus, RefreshCw, Trash2, Type, Upload, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, CardHeader, EmptyState, Field, Input, PageHeader, Skeleton, statusTone, Textarea } from "@/components/ui/primitives";
import { ApiError, del, post, upload } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { KnowledgeBase, KnowledgeDoc } from "@/lib/types";
import { cn, relative } from "@/lib/utils";
import { useAgentOptions, useKnowledgeBases } from "./agents/hooks";

const SRC_ICON = { file: FileText, url: Globe, text: Type, faq: HelpCircle };
const fmtSize = (b: number | null) => (b == null ? "" : b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);
const err = (e: unknown, f: string) => toast.error(e instanceof ApiError ? e.message : f);

export default function Knowledge() {
  const { data, isLoading, refetch } = useKnowledgeBases();
  const { data: opts } = useAgentOptions();
  const { can } = useAuth();
  const manage = can("knowledge.manage");
  const qc = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const kb = data?.find((k) => k.id === selected) ?? data?.[0];
  const busy = data?.some((k) => k.counts.pending + k.counts.processing > 0);
  useEffect(() => { if (!busy) return; const t = setInterval(() => refetch(), 4000); return () => clearInterval(t); }, [busy, refetch]);
  const inval = () => qc.invalidateQueries({ queryKey: ["knowledge-bases"] });

  return (
    <div className="space-y-6">
      <PageHeader title="Knowledge base" description="Teach your agents about your business with documents, web pages and FAQs."
        actions={manage && <Button onClick={() => setCreateOpen(true)}><Plus />New knowledge base</Button>} />
      {opts && !opts.engine_ready && <Alert tone="warning">Adding sources becomes available once the platform administrator enables the voice engine.</Alert>}
      {isLoading ? <Skeleton className="h-80" /> : !data?.length ? (
        <Card><EmptyState icon={BookOpen} title="No knowledge yet" description="Create a knowledge base, add your price list, FAQs or website, then attach it to an agent."
          action={manage && <Button onClick={() => setCreateOpen(true)}><Plus />Create knowledge base</Button>} /></Card>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
          <Card className="h-fit p-2">
            {data.map((k) => (
              <button key={k.id} onClick={() => setSelected(k.id)} className={cn("w-full rounded-lg px-3 py-2.5 text-left", kb?.id === k.id ? "bg-brand-50 text-brand-800" : "hover:bg-slate-50")}>
                <span className="block text-sm font-medium">{k.name}</span>
                <span className="text-xs text-slate-500">{k.documents.length} source{k.documents.length === 1 ? "" : "s"} · {k.agents.length} agent{k.agents.length === 1 ? "" : "s"}</span>
              </button>
            ))}
          </Card>
          {kb && <KbDetail kb={kb} manage={manage} engineReady={!!opts?.engine_ready} onChanged={inval} onDeleted={() => { setSelected(null); inval(); }} />}
        </div>
      )}
      <CreateKb open={createOpen} onOpenChange={setCreateOpen} onCreated={(k) => { inval(); setSelected(k.id); }} />
    </div>
  );
}

function CreateKb({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (v: boolean) => void; onCreated: (k: KnowledgeBase) => void }) {
  const [name, setName] = useState(""); const [description, setDescription] = useState(""); const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="New knowledge base"
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button loading={busy} disabled={name.trim().length < 2} onClick={async () => {
          setBusy(true);
          try { const k = await post<KnowledgeBase>("/knowledge-bases", { name: name.trim(), description: description.trim() || null }); onCreated(k); onOpenChange(false); setName(""); setDescription(""); toast.success("Knowledge base created."); }
          catch (e) { err(e, "Couldn't create."); } finally { setBusy(false); }
        }}>Create</Button></>}>
      <div className="space-y-4">
        <Field label="Name" htmlFor="kbname"><Input id="kbname" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} placeholder="e.g. Clinic information" /></Field>
        <Field label="Description (optional)" htmlFor="kbdesc"><Textarea id="kbdesc" rows={2} value={description} maxLength={500} onChange={(e) => setDescription(e.target.value)} /></Field>
      </div>
    </Modal>
  );
}

function KbDetail({ kb, manage, engineReady, onChanged, onDeleted }: { kb: KnowledgeBase; manage: boolean; engineReady: boolean; onChanged: () => void; onDeleted: () => void }) {
  const [add, setAdd] = useState<null | "file" | "url" | "text" | "faq">(null);
  return (
    <Card>
      <CardHeader title={kb.name} description={kb.description ?? (kb.agents.length ? `Used by ${kb.agents.map((a) => a.name).join(", ")}` : "Not attached to any agent yet")}
        action={manage && <Confirm danger trigger={<Button variant="danger-ghost" size="sm"><Trash2 />Delete</Button>} title={`Delete "${kb.name}"?`}
          description={`All ${kb.documents.length} sources will be removed${kb.agents.length ? ` and ${kb.agents.length} agent(s) will stop using them` : ""}. This can't be undone.`} confirmLabel="Delete"
          onConfirm={async () => { try { await del(`/knowledge-bases/${kb.id}`); toast.success("Knowledge base deleted."); onDeleted(); } catch (e) { err(e, "Couldn't delete."); } }} />} />
      {manage && engineReady && <div className="flex flex-wrap gap-2 border-b border-slate-100 px-6 pb-4">
        <Button size="sm" variant="secondary" onClick={() => setAdd("file")}><Upload />Upload files</Button>
        <Button size="sm" variant="secondary" onClick={() => setAdd("url")}><Globe />Add web page</Button>
        <Button size="sm" variant="secondary" onClick={() => setAdd("text")}><Type />Add text</Button>
        <Button size="sm" variant="secondary" onClick={() => setAdd("faq")}><HelpCircle />Add FAQs</Button>
      </div>}
      {!kb.documents.length ? <p className="px-6 py-12 text-center text-sm text-slate-500">No sources yet. Add a document, a web page, some text or FAQs.</p> : (
        <ul className="divide-y divide-slate-100">{kb.documents.map((d) => <DocRow key={d.id} d={d} manage={manage} onChanged={onChanged} />)}</ul>
      )}
      {add && <AddSource kind={add} kbId={kb.id} onClose={() => setAdd(null)} onAdded={onChanged} />}
    </Card>
  );
}

function DocRow({ d, manage, onChanged }: { d: KnowledgeDoc; manage: boolean; onChanged: () => void }) {
  const Icon = SRC_ICON[d.source_type];
  const [busy, setBusy] = useState(false);
  return (
    <li className="flex items-start gap-3 px-6 py-3">
      <Icon className="mt-0.5 size-4 text-slate-400" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium text-slate-900">{d.name}</p>
        <p className="truncate text-xs text-slate-500">{d.source_url ?? d.file_name ?? d.source_type.toUpperCase()} {d.size_bytes ? `· ${fmtSize(d.size_bytes)}` : ""} · {relative(d.created_at)}</p>
        {d.error_message && <p className="mt-1 text-xs text-rose-600">{d.error_message}</p>}
      </div>
      <Badge tone={statusTone(d.status === "ready" ? "active" : d.status)}>{d.status === "pending" ? "queued" : d.status}</Badge>
      {manage && d.can_retry && <Button size="sm" variant="ghost" loading={busy} onClick={async () => { setBusy(true); try { await post(`/knowledge-bases/documents/${d.id}/retry`); onChanged(); } catch (e) { err(e, "Retry failed."); } finally { setBusy(false); } }}><RefreshCw />Retry</Button>}
      {manage && <Confirm danger trigger={<Button size="icon" variant="ghost" aria-label={`Delete ${d.name}`}><Trash2 /></Button>} title={`Delete "${d.name}"?`} description="Agents using this knowledge base will no longer use this source." confirmLabel="Delete"
        onConfirm={async () => { try { await del(`/knowledge-bases/documents/${d.id}`); onChanged(); toast.success("Source deleted."); } catch (e) { err(e, "Couldn't delete."); } }} />}
    </li>
  );
}

function AddSource({ kind, kbId, onClose, onAdded }: { kind: "file" | "url" | "text" | "faq"; kbId: string; onClose: () => void; onAdded: () => void }) {
  const [files, setFiles] = useState<File[]>([]); const [url, setUrl] = useState(""); const [name, setName] = useState(""); const [text, setText] = useState("");
  const [faqs, setFaqs] = useState([{ question: "", answer: "" }]);
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null);
  const total = files.reduce((n, f) => n + f.size, 0);
  const valid = kind === "file" ? files.length > 0 && files.length <= 10 && total <= 50 * 1048576 && files.every((f) => f.size <= 20 * 1048576) : kind === "url" ? /^https?:\/\/.+\..+/.test(url) : kind === "text" ? name.trim().length >= 2 && text.trim().length >= 20 : faqs.some((f) => f.question.trim().length >= 3 && f.answer.trim());
  const submit = async () => {
    setBusy(true); setError(null);
    try {
      const base = `/knowledge-bases/${kbId}/documents`;
      if (kind === "file") { const fd = new FormData(); files.forEach((f) => fd.append("files", f)); await upload(`${base}/files`, fd); }
      else if (kind === "url") await post(`${base}/url`, { url, name: name.trim() || null });
      else if (kind === "text") await post(`${base}/text`, { name: name.trim(), text });
      else await post(`${base}/faq`, { name: name.trim() || "Frequently asked questions", items: faqs.filter((f) => f.question.trim().length >= 3 && f.answer.trim()) });
      onAdded(); onClose(); toast.success("Source added. Processing has started.");
    } catch (e) { setError(e instanceof ApiError ? e.message : "Couldn't add this source."); } finally { setBusy(false); }
  };
  const title = { file: "Upload files", url: "Add a web page", text: "Add text", faq: "Add FAQs" }[kind];
  return (
    <Modal open onOpenChange={(v) => !v && onClose()} title={title} size={kind === "faq" || kind === "text" ? "lg" : "md"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={submit} loading={busy} disabled={!valid}>Add</Button></>}>
      <div className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        {kind === "file" && <Field label="Files" htmlFor="kbfiles" hint="PDF, DOCX, TXT or CSV · up to 20 MB each · up to 10 files at once">
          <Input id="kbfiles" type="file" multiple accept=".pdf,.docx,.txt,.csv" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          {files.length > 10 && <p className="mt-1 text-xs text-rose-600">Select at most 10 files.</p>}
          {files.some((f) => f.size > 20 * 1048576) && <p className="mt-1 text-xs text-rose-600">Each file must be 20 MB or smaller.</p>}
          {total > 50 * 1048576 && <p className="mt-1 text-xs text-rose-600">Upload at most 50 MB at a time.</p>}</Field>}
        {kind === "url" && <><Field label="Page address" htmlFor="kburl" hint="The page must be publicly accessible."><Input id="kburl" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.example.com/services" /></Field>
          <Field label="Name (optional)" htmlFor="kbuname"><Input id="kbuname" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} /></Field></>}
        {kind === "text" && <><Field label="Title" htmlFor="kbtname"><Input id="kbtname" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="e.g. Opening hours and location" /></Field>
          <Field label="Content" htmlFor="kbtext" hint={`${text.length.toLocaleString()} / 200,000 characters`}><Textarea id="kbtext" rows={10} value={text} maxLength={200000} onChange={(e) => setText(e.target.value)} /></Field></>}
        {kind === "faq" && <>
          <Field label="Title" htmlFor="kbfname"><Input id="kbfname" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} placeholder="Frequently asked questions" /></Field>
          {faqs.map((f, i) => (
            <div key={i} className="space-y-2 rounded-xl border border-slate-200 p-3">
              <div className="flex gap-2"><Input value={f.question} placeholder="Question" aria-label={`Question ${i + 1}`} maxLength={500} onChange={(e) => setFaqs(faqs.map((x, j) => (j === i ? { ...x, question: e.target.value } : x)))} />
                {faqs.length > 1 && <Button variant="ghost" size="icon" aria-label="Remove question" onClick={() => setFaqs(faqs.filter((_, j) => j !== i))}><X /></Button>}</div>
              <Textarea rows={2} value={f.answer} placeholder="Answer" aria-label={`Answer ${i + 1}`} maxLength={4000} onChange={(e) => setFaqs(faqs.map((x, j) => (j === i ? { ...x, answer: e.target.value } : x)))} />
            </div>
          ))}
          {faqs.length < 200 && <Button variant="ghost" size="sm" onClick={() => setFaqs([...faqs, { question: "", answer: "" }])}><Plus />Add question</Button>}
        </>}
      </div>
    </Modal>
  );
}
