import { ArrowLeft, CircleDollarSign, Gauge, Layers, ScrollText, Settings2, ShieldCheck, Users, Webhook } from "lucide-react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { Logo } from "@/components/brand/Logo";
import { cn } from "@/lib/utils";
import { Sidebar } from "./AppShell";

const items = [
  { to: "/admin", label: "Overview", icon: Gauge },
  { to: "/admin/customers", label: "Customers", icon: Users },
  { to: "/admin/plans", label: "Plans & pricing", icon: Layers },
  { to: "/admin/finance", label: "Finance", icon: CircleDollarSign },
  { to: "/admin/integrations", label: "Infrastructure", icon: ShieldCheck },
  { to: "/admin/webhooks", label: "Event delivery", icon: Webhook },
  { to: "/admin/audit", label: "Audit log", icon: ScrollText },
  { to: "/admin/settings", label: "Platform settings", icon: Settings2 },
];

export function AdminShell() {
  return (
    <div className="flex h-screen overflow-hidden">
      <div className="hidden md:block">
        <Sidebar>
          <div className="px-5 py-5"><Logo light /><p className="mt-2 text-[11px] font-semibold uppercase tracking-wider text-violet-300">Platform admin</p></div>
          <nav className="flex-1 space-y-0.5 px-3">
            {items.map((it) => (
              <NavLink key={it.to} to={it.to} end={it.to === "/admin"} className={({ isActive }) => cn("flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] font-medium",
                isActive ? "bg-white/10 text-white" : "text-indigo-100/70 hover:bg-white/5 hover:text-white")}>
                <it.icon className="size-4" />{it.label}
              </NavLink>
            ))}
          </nav>
          <Link to="/app" className="m-3 flex items-center gap-2 rounded-lg px-3 py-2 text-[13px] text-indigo-200 hover:bg-white/5"><ArrowLeft className="size-4" />Back to workspace</Link>
        </Sidebar>
      </div>
      <main className="flex-1 overflow-y-auto">
        <div className="flex gap-2 overflow-x-auto border-b border-slate-200 bg-white px-4 py-2 md:hidden">
          {items.map((it) => <NavLink key={it.to} to={it.to} end={it.to === "/admin"} className={({ isActive }) => cn("whitespace-nowrap rounded-md px-2.5 py-1 text-sm", isActive ? "bg-brand-50 text-brand-700" : "text-slate-600")}>{it.label}</NavLink>)}
        </div>
        <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 fade-in"><Outlet /></div>
      </main>
    </div>
  );
}
