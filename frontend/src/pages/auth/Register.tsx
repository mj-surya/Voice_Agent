import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { z } from "zod";
import { AuthLayout } from "@/components/layout/AuthLayout";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/primitives";
import { useAuth } from "@/lib/auth";
import { applyServerErrors, passwordRule } from "@/lib/forms";

const schema = z.object({
  full_name: z.string().trim().min(2, "Enter your full name"),
  business_name: z.string().trim().min(2, "Enter your business name"),
  email: z.string().min(1, "Enter your email").email("Enter a valid email"),
  password: passwordRule(z),
});
type F = z.infer<typeof schema>;

export default function Register() {
  const { register: signUp } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const invite = params.get("invite");
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm<F>({ resolver: zodResolver(schema) });

  const onSubmit = async (v: F) => {
    try {
      const verificationEmailSent = await signUp(v);
      if (!verificationEmailSent) {
        toast.warning("Account created, but the verification email couldn't be sent. Check the email service settings.");
      }
      nav(invite ? `/accept-invite?token=${invite}` : "/onboarding", { replace: true });
    } catch (e) {
      applyServerErrors(e, setError);
    }
  };

  return (
    <AuthLayout title="Create your account" subtitle="Set up AI calling for your business in minutes. No credit card needed for the trial."
      footer={<>Already have an account? <Link to="/login" className="font-medium text-brand-600 hover:underline">Sign in</Link></>}>
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
        <Field label="Your full name" htmlFor="full_name" error={errors.full_name?.message}>
          <Input id="full_name" autoComplete="name" aria-invalid={!!errors.full_name} {...register("full_name")} />
        </Field>
        <Field label="Business name" htmlFor="business_name" error={errors.business_name?.message}>
          <Input id="business_name" autoComplete="organization" aria-invalid={!!errors.business_name} {...register("business_name")} />
        </Field>
        <Field label="Work email" htmlFor="email" error={errors.email?.message}>
          <Input id="email" type="email" autoComplete="email" aria-invalid={!!errors.email} {...register("email")} />
        </Field>
        <Field label="Password" htmlFor="password" error={errors.password?.message} hint="At least 10 characters, with a letter and a number.">
          <Input id="password" type="password" autoComplete="new-password" aria-invalid={!!errors.password} {...register("password")} />
        </Field>
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>Create account</Button>
        <p className="text-center text-xs text-slate-500">By creating an account you agree to the Terms of Service and Privacy Policy.</p>
      </form>
    </AuthLayout>
  );
}
