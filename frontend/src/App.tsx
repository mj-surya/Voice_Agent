import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AdminShell } from "@/components/layout/AdminShell";
import { AppShell } from "@/components/layout/AppShell";
import { useAuth } from "@/lib/auth";
import { AdminAudit, AdminCustomerDetail, AdminCustomers, AdminFinance, AdminIntegrations, AdminOverview, AdminPlans, AdminSettings, AdminWebhooks } from "@/pages/admin/Admin";
import Login from "@/pages/auth/Login";
import { AcceptInvite, ForgotPassword, ResetPassword, VerifyEmail } from "@/pages/auth/Recovery";
import Register from "@/pages/auth/Register";
import Billing from "@/pages/Billing";
import Dashboard from "@/pages/Dashboard";
import OnboardingWizard from "@/pages/onboarding/OnboardingWizard";
import AgentEditor from "@/pages/agents/AgentEditor";
import AgentList from "@/pages/agents/AgentList";
import Conversations from "@/pages/Conversations";
import Knowledge from "@/pages/Knowledge";
import Numbers from "@/pages/Numbers";
import Connections from "@/pages/PhoneSystem";
import Voices from "@/pages/Voices";
import Settings from "@/pages/settings/Settings";
import Contacts from "@/pages/Contacts";
import Campaigns from "@/pages/Campaigns";
import Reports from "@/pages/Reports";

const Splash = () => <div className="grid h-screen place-items-center"><Loader2 className="size-6 animate-spin text-brand-600" /></div>;

function RequireAuth({ children, admin }: { children: ReactNode; admin?: boolean }) {
  const { user, ready, workspace } = useAuth();
  const loc = useLocation();
  if (!ready) return <Splash />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (admin && !user.is_super_admin) return <Navigate to="/app" replace />;
  if (!admin && !workspace) return user.is_super_admin ? <Navigate to="/admin" replace /> : <NoWorkspace />;
  return <>{children}</>;
}

function NoWorkspace() {
  const { logout } = useAuth();
  return (
    <div className="grid h-screen place-items-center p-6 text-center">
      <div className="max-w-sm space-y-3">
        <h1 className="text-lg font-semibold">You're not a member of any workspace</h1>
        <p className="text-sm text-slate-500">Ask a workspace owner to invite you, or contact support.</p>
        <button className="text-sm font-medium text-brand-600 hover:underline" onClick={() => logout()}>Sign out</button>
      </div>
    </div>
  );
}

function GuestOnly({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  if (!ready) return <Splash />;
  if (user) return <Navigate to={user.is_super_admin ? "/admin" : "/app"} replace />;
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/app" replace />} />
      <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
      <Route path="/register" element={<GuestOnly><Register /></GuestOnly>} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/accept-invite" element={<AcceptInvite />} />
      <Route path="/onboarding" element={<RequireAuth><OnboardingWizard /></RequireAuth>} />
      <Route path="/app" element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<Dashboard />} />
        <Route path="connections" element={<Connections />} />
        <Route path="billing" element={<Billing />} />
        <Route path="agents" element={<AgentList />} />
        <Route path="agents/:id" element={<AgentEditor />} />
        <Route path="voices" element={<Voices />} />
        <Route path="knowledge" element={<Knowledge />} />
        <Route path="numbers" element={<Numbers />} />
        <Route path="conversations" element={<Conversations />} />
        <Route path="conversations/:id" element={<Conversations />} />
        <Route path="contacts" element={<Contacts />} />
        <Route path="campaigns" element={<Campaigns />} />
        <Route path="reports" element={<Reports />} />
        <Route path="settings/*" element={<Settings />} />
      </Route>
      <Route path="/admin" element={<RequireAuth admin><AdminShell /></RequireAuth>}>
        <Route index element={<AdminOverview />} />
        <Route path="customers" element={<AdminCustomers />} />
        <Route path="customers/:id" element={<AdminCustomerDetail />} />
        <Route path="plans" element={<AdminPlans />} />
        <Route path="finance" element={<AdminFinance />} />
        <Route path="integrations" element={<AdminIntegrations />} />
        <Route path="webhooks" element={<AdminWebhooks />} />
        <Route path="audit" element={<AdminAudit />} />
        <Route path="settings" element={<AdminSettings />} />
      </Route>
      <Route path="*" element={<Navigate to="/app" replace />} />
    </Routes>
  );
}
