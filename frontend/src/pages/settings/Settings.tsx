import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Laptop, MailPlus, ScrollText, Trash2, UserMinus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { toast } from "sonner";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Confirm, Modal } from "@/components/ui/dialog";
import { Alert, Badge, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Select, Table, Td, Textarea } from "@/components/ui/primitives";
import { del, get, patch, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyServerErrors, passwordRule } from "@/lib/forms";
import { cn, dateTime, humanizeAction, relative } from "@/lib/utils";

function ProfileTab() {
  const { user, reload } = useAuth();
  const qc = useQueryClient();
  const schema = z.object({ full_name: z.string().trim().min(2, "Enter your name"), phone: z.string().optional() });
  const pf = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), values: { full_name: user?.full_name ?? "", phone: user?.phone ?? "" } });
  const pwSchema = z.object({ current_password: z.string().min(1, "Enter your current password"), new_password: passwordRule(z) });
  const pw = useForm<z.infer<typeof pwSchema>>({ resolver: zodResolver(pwSchema) });
  const { data: sessions = [] } = useQuery({ queryKey: ["sessions"], queryFn: () => get<any[]>("/auth/sessions", false) });
  return (
    <div className="space-y-6">
      {user && !user.email_verified && (
        <Alert tone="warning" title="Verify your email address">
          We sent a link to {user.email}.{" "}
          <button className="font-medium underline" onClick={async () => { try { const r = await post("/auth/resend-verification", undefined, false); toast.success(r.message); } catch (e) { applyServerErrors(e); } }}>Send a new link</button>
        </Alert>
      )}
      <Card>
        <CardHeader title="Your profile" description={user?.email} />
        <CardBody>
          <form noValidate className="grid max-w-xl gap-4 sm:grid-cols-2" onSubmit={pf.handleSubmit(async (v) => {
            try { await patch("/auth/me", v, false); await reload(); toast.success("Profile saved."); } catch (e) { applyServerErrors(e, pf.setError); }
          })}>
            <Field label="Full name" htmlFor="full_name" error={pf.formState.errors.full_name?.message}><Input id="full_name" {...pf.register("full_name")} /></Field>
            <Field label="Mobile number" htmlFor="phone" error={pf.formState.errors.phone?.message}><Input id="phone" placeholder="+91 98765 43210" {...pf.register("phone")} /></Field>
            <div className="sm:col-span-2"><Button type="submit" loading={pf.formState.isSubmitting}>Save profile</Button></div>
          </form>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Change password" description="Other devices will be signed out." />
        <CardBody>
          <form noValidate className="grid max-w-xl gap-4 sm:grid-cols-2" onSubmit={pw.handleSubmit(async (v) => {
            try { await post("/auth/change-password", v, false); pw.reset(); qc.invalidateQueries({ queryKey: ["sessions"] }); toast.success("Password changed."); }
            catch (e) { applyServerErrors(e, pw.setError); }
          })}>
            <Field label="Current password" htmlFor="current_password" error={pw.formState.errors.current_password?.message}><Input id="current_password" type="password" autoComplete="current-password" {...pw.register("current_password")} /></Field>
            <Field label="New password" htmlFor="new_password" error={pw.formState.errors.new_password?.message}><Input id="new_password" type="password" autoComplete="new-password" {...pw.register("new_password")} /></Field>
            <div className="sm:col-span-2"><Button type="submit" loading={pw.formState.isSubmitting}>Update password</Button></div>
          </form>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Active sessions" />
        <ul className="divide-y divide-slate-100">{sessions.map((s) => (
          <li key={s.id} className="flex items-center gap-3 px-6 py-3 text-sm">
            <Laptop className="size-4 text-slate-400" />
            <div className="min-w-0 flex-1"><p className="truncate text-slate-700">{s.user_agent ?? "Unknown device"}</p><p className="text-xs text-slate-400">{s.ip_address} · signed in {relative(s.created_at)}</p></div>
            {s.current ? <Badge tone="green">This device</Badge> :
              <Button size="sm" variant="ghost" onClick={async () => { try { await del(`/auth/sessions/${s.id}`, false); qc.invalidateQueries({ queryKey: ["sessions"] }); toast.success("Signed out."); } catch (e) { applyServerErrors(e); } }}>Sign out</Button>}
          </li>))}
        </ul>
      </Card>
      <Card>
        <CardHeader title="Delete account" />
        <CardBody className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-slate-600">{user?.deletion_requested_at ? `Deletion requested on ${dateTime(user.deletion_requested_at)}. Our team will confirm by email.` : "Request permanent deletion of your account and personal data."}</p>
          {user?.deletion_requested_at
            ? <Button variant="secondary" onClick={async () => { await del("/auth/delete-request", false); await reload(); toast.success("Deletion request cancelled."); }}>Cancel request</Button>
            : <Confirm danger title="Request account deletion?" confirmLabel="Request deletion" description="We'll review the request and permanently delete your account and personal data. Workspaces you own must be transferred or closed first."
                onConfirm={async () => { await post("/auth/delete-request", undefined, false); await reload(); toast.success("Deletion requested."); }}
                trigger={<Button variant="danger-ghost"><Trash2 />Request deletion</Button>} />}
        </CardBody>
      </Card>
    </div>
  );
}

function WorkspaceTab() {
  const { workspace, reload, can } = useAuth();
  const schema = z.object({ name: z.string().trim().min(2, "Enter a name"), business_email: z.string().email("Enter a valid email").or(z.literal("")),
    contact_number: z.string().optional(), website: z.string().url("Enter a full URL").or(z.literal("")), description: z.string().max(2000).optional() });
  const f = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), values: {
    name: workspace?.name ?? "", business_email: workspace?.business_email ?? "", contact_number: workspace?.contact_number ?? "",
    website: workspace?.website ?? "", description: workspace?.description ?? "" } });
  const editable = can("workspace.manage");
  return (
    <Card>
      <CardHeader title="Business profile" description="Shown to your team and used as background for your AI agents." />
      <CardBody>
        <form noValidate className="grid max-w-2xl gap-4 sm:grid-cols-2" onSubmit={f.handleSubmit(async (v) => {
          try {
            await patch("/workspace", { ...v, business_email: v.business_email || null, contact_number: v.contact_number || null, website: v.website || null });
            await reload(); toast.success("Business profile saved.");
          } catch (e) { applyServerErrors(e, f.setError); }
        })}>
          <fieldset disabled={!editable} className="contents">
            <Field label="Business name" htmlFor="ws-name" error={f.formState.errors.name?.message}><Input id="ws-name" {...f.register("name")} /></Field>
            <Field label="Business email" htmlFor="ws-email" error={f.formState.errors.business_email?.message}><Input id="ws-email" {...f.register("business_email")} /></Field>
            <Field label="Contact number" htmlFor="ws-phone" error={f.formState.errors.contact_number?.message}><Input id="ws-phone" {...f.register("contact_number")} /></Field>
            <Field label="Website" htmlFor="ws-web" error={f.formState.errors.website?.message}><Input id="ws-web" {...f.register("website")} /></Field>
            <Field label="Description" htmlFor="ws-desc" className="sm:col-span-2"><Textarea id="ws-desc" {...f.register("description")} /></Field>
          </fieldset>
          {editable && <div className="sm:col-span-2"><Button type="submit" loading={f.formState.isSubmitting}>Save changes</Button></div>}
        </form>
      </CardBody>
    </Card>
  );
}

function TeamTab() {
  const { can, workspace } = useAuth();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const { data } = useQuery({ queryKey: ["members"], queryFn: () => get("/workspace/members"), enabled: can("members.view") });
  const { data: roles = [] } = useQuery({ queryKey: ["roles"], queryFn: () => get<any[]>("/roles", false) });
  const assignable = roles.filter((r) => r.key !== "owner");
  const schema = z.object({ email: z.string().email("Enter a valid email"), role: z.string().min(1) });
  const f = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { role: "viewer" } });
  const refresh = () => qc.invalidateQueries({ queryKey: ["members"] });
  const changeRole = useMutation({ mutationFn: ({ id, role }: { id: string; role: string }) => patch(`/workspace/members/${id}`, { role }), onSuccess: () => { refresh(); toast.success("Role updated."); }, onError: (e) => applyServerErrors(e) });
  if (!can("members.view")) return <Alert tone="info">You don't have access to team settings.</Alert>;
  const manage = can("members.manage");
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title="Team members" description={`People with access to ${workspace?.name}.`} action={manage && <Button size="sm" onClick={() => setOpen(true)}><MailPlus />Invite</Button>} />
        <Table head={["Name", "Role", "Joined", ""]}>
          {data?.members.map((m: any) => (
            <tr key={m.id}>
              <Td><p className="font-medium text-slate-800">{m.full_name}{m.is_you && <span className="ml-1 text-xs text-slate-400">(you)</span>}</p><p className="text-xs text-slate-500">{m.email}</p></Td>
              <Td>{manage && m.role !== "owner" && !m.is_you ? (
                <Select aria-label={`Role for ${m.full_name}`} className="h-8 w-44" value={m.role} onChange={(e) => changeRole.mutate({ id: m.id, role: e.target.value })}>
                  {assignable.map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}
                </Select>) : <Badge tone={m.role === "owner" ? "violet" : "neutral"}>{m.role_name}</Badge>}</Td>
              <Td className="text-slate-500">{relative(m.joined_at)}</Td>
              <Td className="text-right">{manage && m.role !== "owner" && !m.is_you && (
                <Confirm danger title={`Remove ${m.full_name}?`} confirmLabel="Remove" description="They'll lose access to this workspace immediately."
                  onConfirm={async () => { try { await del(`/workspace/members/${m.id}`); refresh(); toast.success("Member removed."); } catch (e) { applyServerErrors(e); } }}
                  trigger={<Button size="icon" variant="ghost" aria-label={`Remove ${m.full_name}`}><UserMinus /></Button>} />)}</Td>
            </tr>))}
        </Table>
      </Card>
      {!!data?.invitations.length && (
        <Card>
          <CardHeader title="Pending invitations" />
          <Table head={["Email", "Role", "Expires", ""]}>
            {data.invitations.map((i: any) => (
              <tr key={i.id}><Td>{i.email}</Td><Td>{i.role_name}</Td><Td>{i.expired ? <Badge tone="red">Expired</Badge> : dateTime(i.expires_at)}</Td>
                <Td className="text-right">{manage && <Button size="sm" variant="ghost" onClick={async () => { await del(`/workspace/invitations/${i.id}`); refresh(); toast.success("Invitation revoked."); }}>Revoke</Button>}</Td></tr>))}
          </Table>
        </Card>
      )}
      <Card>
        <CardHeader title="What each role can do" />
        <CardBody className="grid gap-3 sm:grid-cols-2">{roles.map((r) => <div key={r.key} className="rounded-xl border border-slate-200 p-3"><p className="text-sm font-medium">{r.name}</p><p className="text-[13px] text-slate-500">{r.description}</p></div>)}</CardBody>
      </Card>
      <Modal open={open} onOpenChange={setOpen} title="Invite a teammate" description="They'll get an email with a link to join."
        footer={<><Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button><Button loading={f.formState.isSubmitting} onClick={f.handleSubmit(async (v) => {
          try { await post("/workspace/invitations", v); f.reset({ email: "", role: v.role }); setOpen(false); refresh(); toast.success(`Invitation sent to ${v.email}.`); } catch (e) { applyServerErrors(e, f.setError); }
        })}>Send invitation</Button></>}>
        <div className="space-y-4">
          <Field label="Email" htmlFor="inv-email" error={f.formState.errors.email?.message}><Input id="inv-email" type="email" {...f.register("email")} /></Field>
          <Field label="Role" htmlFor="inv-role" hint={assignable.find((r) => r.key === f.watch("role"))?.description}>
            <Select id="inv-role" {...f.register("role")}>{assignable.map((r) => <option key={r.key} value={r.key}>{r.name}</option>)}</Select>
          </Field>
        </div>
      </Modal>
    </div>
  );
}

function ActivityTab() {
  const { can } = useAuth();
  const { data = [] } = useQuery({ queryKey: ["audit"], queryFn: () => get<any[]>("/audit-logs?limit=100"), enabled: can("audit.view") });
  if (!can("audit.view")) return <Alert tone="info">You don't have access to the activity log.</Alert>;
  return (
    <Card>
      <CardHeader title="Activity log" description="Every important change in this workspace." />
      <Table head={["Event", "By", "IP", "When"]} empty={!data.length && <EmptyState icon={ScrollText} title="No activity yet" />}>
        {data.map((a) => <tr key={a.id}><Td className="font-medium">{humanizeAction(a.action)}</Td><Td>{a.actor ?? "System"}</Td><Td className="text-slate-500">{a.ip_address ?? "—"}</Td><Td className="text-slate-500">{dateTime(a.created_at)}</Td></tr>)}
      </Table>
    </Card>
  );
}

const tabs = [["profile", "Profile"], ["workspace", "Business"], ["team", "Team"], ["activity", "Activity log"]];

export default function Settings() {
  return (
    <>
      <PageHeader title="Settings" />
      <div className="mb-6 flex gap-1 overflow-x-auto border-b border-slate-200">
        {tabs.map(([k, l]) => <NavLink key={k} to={`/app/settings/${k}`} className={({ isActive }) => cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", isActive ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")}>{l}</NavLink>)}
      </div>
      <Routes>
        <Route index element={<Navigate to="profile" replace />} />
        <Route path="profile" element={<ProfileTab />} />
        <Route path="workspace" element={<WorkspaceTab />} />
        <Route path="team" element={<TeamTab />} />
        <Route path="activity" element={<ActivityTab />} />
      </Routes>
    </>
  );
}
