import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, MailCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { z } from "zod";
import { AuthLayout } from "@/components/layout/AuthLayout";
import { Button } from "@/components/ui/button";
import { Alert, Field, Input } from "@/components/ui/primitives";
import { ApiError, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyServerErrors, passwordRule } from "@/lib/forms";

export function ForgotPassword() {
  const [sent, setSent] = useState(false);
  const schema = z.object({ email: z.string().email("Enter a valid email") });
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<{ email: string }>({ resolver: zodResolver(schema) });
  return (
    <AuthLayout title="Reset your password" subtitle="We'll email you a secure link to choose a new password."
      footer={<Link to="/login" className="font-medium text-brand-600 hover:underline">Back to sign in</Link>}>
      {sent ? (
        <Alert tone="success" title="Check your inbox">If an account exists for that email, a reset link is on its way. It expires in 30 minutes.</Alert>
      ) : (
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          try { await post("/auth/forgot-password", v, false); setSent(true); } catch (e) { applyServerErrors(e); }
        })}>
          <Field label="Work email" htmlFor="email" error={errors.email?.message}><Input id="email" type="email" aria-invalid={!!errors.email} {...register("email")} /></Field>
          <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>Send reset link</Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPassword() {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const token = params.get("token") ?? "";
  const schema = z.object({ password: passwordRule(z), confirm: z.string() }).refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords don't match" });
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<{ password: string; confirm: string }>({ resolver: zodResolver(schema) });
  return (
    <AuthLayout title="Choose a new password" footer={<Link to="/login" className="font-medium text-brand-600 hover:underline">Back to sign in</Link>}>
      {!token ? <Alert tone="error">This reset link is incomplete. Please request a new one.</Alert> : (
        <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
          try {
            await post("/auth/reset-password", { token, password: v.password }, false);
            toast.success("Password reset. Please sign in.");
            nav("/login");
          } catch (e) { applyServerErrors(e, setError); }
        })}>
          <Field label="New password" htmlFor="password" error={errors.password?.message}><Input id="password" type="password" autoComplete="new-password" {...register("password")} /></Field>
          <Field label="Confirm password" htmlFor="confirm" error={errors.confirm?.message}><Input id="confirm" type="password" autoComplete="new-password" {...register("confirm")} /></Field>
          <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>Reset password</Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function VerifyEmail() {
  const [params] = useSearchParams();
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  const [msg, setMsg] = useState("");
  const { user, reload } = useAuth();
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    post("/auth/verify-email", { token: params.get("token") ?? "" }, false)
      .then(async () => { setState("ok"); if (user) await reload(); })
      .catch((e) => { setState("error"); setMsg(e instanceof ApiError ? e.message : "Verification failed."); });
  }, [params, reload, user]);
  return (
    <AuthLayout title="Email verification">
      {state === "loading" && <p className="text-sm text-slate-500">Verifying…</p>}
      {state === "ok" && <div className="space-y-4"><Alert tone="success" title="You're verified">Thanks for confirming your email address.</Alert>
        <Button asChild className="w-full"><Link to={user ? "/app" : "/login"}>Continue</Link></Button></div>}
      {state === "error" && <div className="space-y-4"><Alert tone="error">{msg}</Alert><p className="text-sm text-slate-500">Signed in? You can send a new link from Settings → Profile.</p></div>}
    </AuthLayout>
  );
}

export function AcceptInvite() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const { user, reload, switchWorkspace } = useAuth();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  if (!user) {
    return (
      <AuthLayout title="You've been invited" subtitle="Sign in or create an account with the email address the invitation was sent to.">
        <div className="space-y-3">
          <Button asChild className="w-full"><Link to={`/login`} state={{ from: `/accept-invite?token=${token}` }}>Sign in to accept</Link></Button>
          <Button asChild variant="secondary" className="w-full"><Link to={`/register?invite=${token}`}>Create an account</Link></Button>
        </div>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout title="Join the workspace" subtitle={`You're signed in as ${user.email}.`}>
      <div className="space-y-4">
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 p-4"><MailCheck className="size-5 text-brand-600" /><p className="text-sm text-slate-600">Accepting gives you access with the role your teammate chose.</p></div>
        <Button className="w-full" loading={busy} onClick={async () => {
          setBusy(true);
          try {
            const r = await post("/invitations/accept", { token }, false);
            await reload();
            switchWorkspace(r.workspace_id);
            toast.success("You've joined the workspace.", { icon: <CheckCircle2 className="size-4" /> });
            nav("/app");
          } catch (e) { applyServerErrors(e); } finally { setBusy(false); }
        }}>Accept invitation</Button>
      </div>
    </AuthLayout>
  );
}
