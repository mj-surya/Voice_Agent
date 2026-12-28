import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mic2, Search, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, CardBody, EmptyState, Field, Input, PageHeader, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { ApiError, del, get, upload } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { VoiceItem } from "@/lib/types";
import { PlayButton } from "./agents/hooks";

type List = { items: VoiceItem[]; total: number; page: number; page_size: number; facets: { languages: string[]; genders: string[] }; engine_ready: boolean };
const LANG: Record<string, string> = {
  en: "English", ja: "Japanese", zh: "Chinese", de: "German", hi: "Hindi", fr: "French", ko: "Korean",
  pt: "Portuguese", it: "Italian", es: "Spanish", id: "Indonesian", nl: "Dutch", tr: "Turkish",
  fil: "Filipino", pl: "Polish", sv: "Swedish", bg: "Bulgarian", ro: "Romanian", ar: "Arabic",
  cs: "Czech", el: "Greek", fi: "Finnish", hr: "Croatian", ms: "Malay", sk: "Slovak", da: "Danish",
  uk: "Ukrainian", ru: "Russian", ta: "Tamil", hu: "Hungarian", no: "Norwegian", vi: "Vietnamese",
  te: "Telugu", kn: "Kannada", ml: "Malayalam", mr: "Marathi", bn: "Bengali", gu: "Gujarati",
  pa: "Punjabi", as: "Assamese", or: "Odia", ur: "Urdu", sd: "Sindhi", kok: "Konkani", ks: "Kashmiri",
  doi: "Dogri", bhb: "Bhili",
};

export default function Voices() {
  const { can } = useAuth();
  const [q, setQ] = useState(""); const [language, setLanguage] = useState(""); const [gender, setGender] = useState(""); const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const [sample, setSample] = useState("Namaste! Thank you for calling. How may I help you today?");
  const [cloneOpen, setCloneOpen] = useState(false);
  const qs = new URLSearchParams({ page: String(page), page_size: "24", ...(q && { q }), ...(language && { language }), ...(gender && { gender }), ...(category && { category }) });
  const { data, isLoading } = useQuery({ queryKey: ["voices", qs.toString()], queryFn: () => get<List>(`/voices?${qs}`), placeholderData: keepPreviousData });
  const qc = useQueryClient();
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const reset = (fn: () => void) => { fn(); setPage(1); };

  return (
    <div className="space-y-6">
      <PageHeader title="Voice library" description="Listen to voices and pick the right one for each agent."
        actions={can("agents.manage") && data?.engine_ready && <Button onClick={() => setCloneOpen(true)}><Mic2 />Clone a voice</Button>} />
      {data && !data.engine_ready && <Alert tone="warning">The voice library will be available once the platform administrator enables the voice engine.</Alert>}
      <Card><CardBody className="grid gap-3 md:grid-cols-[1fr_repeat(3,160px)]">
        <div className="relative"><Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" /><Input className="pl-9" placeholder="Search by name, accent or style" value={q} onChange={(e) => reset(() => setQ(e.target.value))} aria-label="Search voices" /></div>
        <Select value={language} onChange={(e) => reset(() => setLanguage(e.target.value))} aria-label="Language"><option value="">All languages</option>{data?.facets.languages.map((l) => <option key={l} value={l}>{LANG[l] ?? l}</option>)}</Select>
        <Select value={gender} onChange={(e) => reset(() => setGender(e.target.value))} aria-label="Gender"><option value="">Any gender</option>{data?.facets.genders.map((g) => <option key={g} value={g} className="capitalize">{g}</option>)}</Select>
        <Select value={category} onChange={(e) => reset(() => setCategory(e.target.value))} aria-label="Type"><option value="">All voices</option><option value="library">Library</option><option value="cloned">Your cloned voices</option></Select>
        <Field label="Try your own words" htmlFor="sample" className="md:col-span-4"><Input id="sample" value={sample} maxLength={300} onChange={(e) => setSample(e.target.value)} /></Field>
      </CardBody></Card>
      {isLoading ? <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-36" />)}</div>
        : !data?.items.length ? <Card><EmptyState icon={Mic2} title="No voices found" description={data?.engine_ready ? "Try a different search or filter." : undefined} /></Card>
          : <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {data.items.map((v) => (
              <Card key={v.id} className="flex flex-col p-5">
                <div className="flex items-start justify-between gap-2">
                  <div><h3 className="font-semibold text-slate-900">{v.name}</h3>
                    <p className="text-[13px] capitalize text-slate-500">{[v.gender, v.accent, v.language && (LANG[v.language] ?? v.language)].filter(Boolean).join(" · ") || "—"}</p>
                    {!!v.languages?.length && <p className="mt-1 text-xs text-slate-500">Languages: {v.languages.map((code) => LANG[code] ?? code).join(", ")}</p>}</div>
                  {v.is_cloned ? <Badge tone="violet">Cloned</Badge> : <Badge>Library</Badge>}
                </div>
                {v.is_usable === false && <p className="mt-2 text-xs text-amber-800">Unavailable on the connected plan. You can preview it, but agents can’t use it.</p>}
                {v.description && <p className="mt-2 line-clamp-2 text-[13px] text-slate-600">{v.description}</p>}
                {!!v.used_by_agents && <p className="mt-2 text-xs text-slate-500">Used by {v.used_by_agents} agent{v.used_by_agents > 1 ? "s" : ""}</p>}
                <div className="mt-auto flex flex-wrap gap-2 pt-4">
                  <PlayButton path={`/voices/${v.id}/preview`} label="Preview" />
                  {v.is_usable !== false && <PlayButton path={`/voices/${v.id}/speak`} body={{ text: sample || "Hello!" }} label="Say my text" />}
                  {v.is_cloned && can("agents.manage") && <Confirm danger trigger={<Button size="sm" variant="danger-ghost"><Trash2 />Delete</Button>} title={`Delete "${v.name}"?`}
                    description="This permanently removes the cloned voice." confirmLabel="Delete voice"
                    onConfirm={async () => { try { await del(`/voices/${v.id}`); qc.invalidateQueries({ queryKey: ["voices"] }); toast.success("Voice deleted."); } catch (e) { toast.error(e instanceof ApiError ? e.message : "Couldn't delete."); } }} />}
                </div>
              </Card>
            ))}
          </div>}
      {data && pages > 1 && <div className="flex items-center justify-center gap-3 text-sm">
        <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <span className="text-slate-500">Page {page} of {pages}</span>
        <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
      </div>}
      <CloneDialog open={cloneOpen} onOpenChange={setCloneOpen} />
    </div>
  );
}

function CloneDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(""); const [description, setDescription] = useState(""); const [consentName, setConsentName] = useState("");
  const [consent, setConsent] = useState(false); const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState<string | null>(null);
  const valid = name.trim().length >= 2 && consentName.trim().length >= 2 && consent && files.length > 0 && files.length <= 5;
  const submit = async () => {
    setBusy(true); setErr(null);
    const fd = new FormData();
    fd.append("name", name.trim()); fd.append("consent", String(consent)); fd.append("consent_name", consentName.trim());
    if (description.trim()) fd.append("description", description.trim());
    files.forEach((f) => fd.append("samples", f));
    try {
      const v = await upload<VoiceItem>("/voices/clone", fd);
      qc.invalidateQueries({ queryKey: ["voices"] });
      toast.success(v.notice ?? `"${v.name}" is ready to use.`);
      onOpenChange(false); setName(""); setDescription(""); setConsentName(""); setConsent(false); setFiles([]);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't clone the voice."); } finally { setBusy(false); }
  };
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Clone a voice" description="Upload 1–5 clear recordings (30 seconds to a few minutes total) of one speaker, without background music."
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={submit} loading={busy} disabled={!valid}><Upload />Create voice</Button></>}>
      <div className="space-y-4">
        {err && <Alert tone="error">{err}</Alert>}
        <Field label="Voice name" htmlFor="vname"><Input id="vname" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder="e.g. Priya — front desk" /></Field>
        <Field label="Description (optional)" htmlFor="vdesc"><Textarea id="vdesc" rows={2} value={description} maxLength={300} onChange={(e) => setDescription(e.target.value)} /></Field>
        <Field label="Audio samples" htmlFor="vfiles" hint="MP3, WAV, M4A, WEBM or OGG · up to 10 MB each">
          <Input id="vfiles" type="file" multiple accept=".mp3,.wav,.m4a,.webm,.ogg,audio/*" onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, 5))} />
        </Field>
        <Field label="Speaker's full name" htmlFor="cname"><Input id="cname" value={consentName} maxLength={120} onChange={(e) => setConsentName(e.target.value)} /></Field>
        <label className="flex gap-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[13px] text-amber-900">
          <input type="checkbox" className="mt-0.5 size-4 accent-brand-600" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>I confirm that the speaker named above has given explicit permission for their voice to be cloned and used by our AI agents, and I'm authorised to give this confirmation. This is recorded in the activity log.</span>
        </label>
      </div>
    </Modal>
  );
}
