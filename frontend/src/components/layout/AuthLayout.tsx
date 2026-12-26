import type { ReactNode } from "react";
import { CheckCircle2 } from "lucide-react";
import { Logo } from "@/components/brand/Logo";

const points = ["Answer every call, 24×7, in your customers' language", "Launch outbound campaigns in minutes", "Transcripts, summaries and insights after every call"];

export function AuthLayout({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <aside className="brand-mesh relative hidden overflow-hidden p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <Logo light />
        <div className="max-w-md">
          <h2 className="text-4xl font-semibold leading-tight tracking-tight">AI voice agents that sound like your best team member.</h2>
          <ul className="mt-8 space-y-3 text-[15px] text-indigo-100">
            {points.map((p) => <li key={p} className="flex gap-3"><CheckCircle2 className="mt-0.5 size-5 shrink-0 text-violet-300" />{p}</li>)}
          </ul>
        </div>
        <p className="text-sm text-indigo-200/70">© {new Date().getFullYear()} Auralink</p>
        <svg className="pointer-events-none absolute -right-24 bottom-24 h-64 w-[36rem] opacity-30" viewBox="0 0 600 200" fill="none" aria-hidden>
          {Array.from({ length: 5 }).map((_, i) => (
            <path key={i} d={`M0 100 Q 75 ${40 + i * 12} 150 100 T 300 100 T 450 100 T 600 100`} stroke="url(#wave)" strokeWidth="2" opacity={1 - i * 0.17} />
          ))}
          <defs><linearGradient id="wave" x1="0" x2="1"><stop stopColor="#818cf8" /><stop offset="1" stopColor="#c084fc" /></linearGradient></defs>
        </svg>
      </aside>
      <main className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-[400px] fade-in">
          <div className="mb-8 lg:hidden"><Logo /></div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1.5 text-sm text-slate-500">{subtitle}</p>}
          <div className="mt-8">{children}</div>
          {footer && <div className="mt-8 text-center text-sm text-slate-500">{footer}</div>}
        </div>
      </main>
    </div>
  );
}
