import { cn } from "@/lib/utils";

/** Auralink mark: an "A" peak rising out of a sound wave — voice becoming intelligence. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={cn("size-8", className)} aria-hidden>
      <defs>
        <linearGradient id="al-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#6366f1" />
          <stop offset="0.6" stopColor="#8b5cf6" />
          <stop offset="1" stopColor="#a855f7" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#al-g)" />
      <g fill="none" stroke="#fff" strokeLinecap="round" strokeLinejoin="round">
        <path d="M19 40 L32 16 L45 40" strokeWidth="5" />
        <path d="M13 47 q4.75 -5 9.5 0 t9.5 0 t9.5 0 t9.5 0" strokeWidth="3.5" opacity=".9" />
      </g>
    </svg>
  );
}

export function Logo({ className, light }: { className?: string; light?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className={cn("text-[17px] font-semibold tracking-tight", light ? "text-white" : "text-slate-900")}>
        Aura<span className={light ? "text-brand-200" : "text-brand-600"}>link</span>
      </span>
    </span>
  );
}
