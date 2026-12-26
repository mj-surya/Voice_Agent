import * as DM from "@radix-ui/react-dropdown-menu";
import { AudioLines, BarChart3, Bot, BookOpen, Building2, ChevronsUpDown, CreditCard, Gauge, LogOut, Megaphone, Menu, MessageSquareText,
  PhoneCall, Plug, Settings, Shield, UserRound, Users, X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { Logo } from "@/components/brand/Logo";
import { Badge } from "@/components/ui/primitives";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

type Item = { to: string; label: string; icon: any; perm?: string };
const groups: { title?: string; items: Item[] }[] = [
  { items: [{ to: "/app", label: "Dashboard", icon: Gauge }] },
  { title: "Build", items: [
    { to: "/app/agents", label: "AI Agent Studio", icon: Bot, perm: "agents.view" },
    { to: "/app/voices", label: "Voice library", icon: AudioLines, perm: "agents.view" },
    { to: "/app/knowledge", label: "Knowledge base", icon: BookOpen, perm: "agents.view" },
    { to: "/app/numbers", label: "Phone numbers", icon: PhoneCall, perm: "numbers.view" },
    { to: "/app/connections", label: "Connections", icon: Plug, perm: "numbers.view" },
  ] },
  { title: "Engage", items: [
    { to: "/app/contacts", label: "Leads & contacts", icon: Users, perm: "contacts.view" },
    { to: "/app/campaigns", label: "Call campaigns", icon: Megaphone, perm: "campaigns.view" },
    { to: "/app/conversations", label: "Conversations", icon: MessageSquareText, perm: "conversations.view" },
    { to: "/app/reports", label: "Business analytics", icon: BarChart3, perm: "reports.view" },
  ] },
  { title: "Workspace", items: [
    { to: "/app/billing", label: "Usage & billing", icon: CreditCard, perm: "billing.view" },
    { to: "/app/settings", label: "Settings", icon: Settings },
  ] },
];

function Nav({ onNavigate }: { onNavigate?: () => void }) {
  const { can, user } = useAuth();
  return (
    <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-4">
      {groups.map((g, i) => (
        <div key={i}>
          {g.title && <p className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-indigo-300/60">{g.title}</p>}
          <ul className="space-y-0.5">
            {g.items.filter((it) => !it.perm || can(it.perm)).map((it) => (
              <li key={it.to}>
                <NavLink to={it.to} end={it.to === "/app"} onClick={onNavigate}
                  className={({ isActive }) => cn("group flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] font-medium transition",
                    isActive ? "bg-white/10 text-white" : "text-indigo-100/70 hover:bg-white/5 hover:text-white")}>
                  <it.icon className="size-4 opacity-80" />
                  <span className="flex-1">{it.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {user?.is_super_admin && (
        <Link to="/admin" onClick={onNavigate} className="mx-0 flex items-center gap-3 rounded-lg border border-white/10 px-3 py-2 text-[13.5px] font-medium text-violet-200 hover:bg-white/5">
          <Shield className="size-4" />Platform admin
        </Link>
      )}
    </nav>
  );
}

function WorkspaceSwitcher() {
  const { workspace, workspaces, switchWorkspace } = useAuth();
  return (
    <DM.Root>
      <DM.Trigger className="mx-3 flex w-[calc(100%-1.5rem)] items-center gap-3 rounded-xl bg-white/5 px-3 py-2.5 text-left ring-1 ring-white/10 hover:bg-white/10">
        <span className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-400 to-violet-500 text-sm font-semibold text-white">
          {workspace?.name?.[0]?.toUpperCase() ?? "?"}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] font-semibold text-white">{workspace?.name ?? "No workspace"}</span>
          <span className="block truncate text-[11px] text-indigo-200/70">{workspace?.role?.name}</span>
        </span>
        <ChevronsUpDown className="size-4 text-indigo-200/60" />
      </DM.Trigger>
      <DM.Portal>
        <DM.Content align="start" sideOffset={6} className="z-50 w-64 rounded-xl border border-slate-200 bg-white p-1 shadow-[var(--shadow-pop)]">
          <DM.Label className="px-2 py-1.5 text-xs font-medium text-slate-500">Workspaces</DM.Label>
          {workspaces.map((w) => (
            <DM.Item key={w.id} onSelect={() => switchWorkspace(w.id)} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-sm outline-none data-[highlighted]:bg-slate-100">
              <Building2 className="size-4 text-slate-400" /><span className="flex-1 truncate">{w.name}</span>
              {w.is_demo && <Badge tone="amber">Demo</Badge>}
            </DM.Item>
          ))}
        </DM.Content>
      </DM.Portal>
    </DM.Root>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  return (
    <DM.Root>
      <DM.Trigger className="flex items-center gap-2 rounded-full p-1 pr-2 hover:bg-slate-100" aria-label="Account menu">
        <span className="grid size-8 place-items-center rounded-full bg-brand-100 text-sm font-semibold text-brand-700">{user?.full_name?.[0]?.toUpperCase()}</span>
        <span className="hidden text-sm font-medium text-slate-700 sm:block">{user?.full_name}</span>
      </DM.Trigger>
      <DM.Portal>
        <DM.Content align="end" sideOffset={6} className="z-50 w-56 rounded-xl border border-slate-200 bg-white p-1 shadow-[var(--shadow-pop)]">
          <div className="px-2 py-2"><p className="truncate text-sm font-medium">{user?.full_name}</p><p className="truncate text-xs text-slate-500">{user?.email}</p></div>
          <DM.Separator className="my-1 h-px bg-slate-100" />
          <DM.Item onSelect={() => nav("/app/settings")} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-sm outline-none data-[highlighted]:bg-slate-100"><UserRound className="size-4" />Your profile</DM.Item>
          <DM.Item onSelect={async () => { await logout(); nav("/login"); }} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 text-sm text-rose-600 outline-none data-[highlighted]:bg-rose-50"><LogOut className="size-4" />Sign out</DM.Item>
        </DM.Content>
      </DM.Portal>
    </DM.Root>
  );
}

export function Sidebar({ children }: { children: ReactNode }) {
  return <aside className="flex h-full w-64 flex-col bg-[#13123a] bg-gradient-to-b from-[#16144a] to-[#0d0c26]">{children}</aside>;
}

export function AppShell() {
  const { user, workspace } = useAuth();
  const [mobile, setMobile] = useState(false);
  const banner = workspace?.is_demo ? "You're viewing a demo workspace. All calls and figures here are simulated." : null;
  return (
    <div className="flex h-screen overflow-hidden">
      <div className="hidden lg:block">
        <Sidebar><div className="px-5 py-5"><Logo light /></div><WorkspaceSwitcher /><Nav /></Sidebar>
      </div>
      {mobile && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="absolute inset-0 bg-slate-950/50" onClick={() => setMobile(false)} />
          <div className="relative"><Sidebar>
            <div className="flex items-center justify-between px-5 py-5"><Logo light /><button aria-label="Close menu" onClick={() => setMobile(false)} className="text-indigo-200"><X className="size-5" /></button></div>
            <WorkspaceSwitcher /><Nav onNavigate={() => setMobile(false)} />
          </Sidebar></div>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white/80 px-4 backdrop-blur sm:px-6">
          <button className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden" aria-label="Open menu" onClick={() => setMobile(true)}><Menu className="size-5" /></button>
          <div className="hidden text-sm text-slate-500 lg:block">{user && !user.email_verified && <VerifyNudge />}</div>
          <UserMenu />
        </header>
        {banner && <div className="border-b border-amber-200 bg-amber-50 px-6 py-2 text-center text-[13px] font-medium text-amber-900">{banner}</div>}
        <main className="flex-1 overflow-y-auto"><div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 fade-in"><Outlet /></div></main>
      </div>
    </div>
  );
}

function VerifyNudge() {
  return <Link to="/app/settings" className="text-amber-700 hover:underline">Please verify your email address</Link>;
}
