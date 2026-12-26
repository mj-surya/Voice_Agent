import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const inr = (v: number | string | null | undefined, opts: Intl.NumberFormatOptions = {}) =>
  v === null || v === undefined || v === ""
    ? "—"
    : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0, ...opts }).format(Number(v));

export const num = (v: number | null | undefined) => (v == null ? "—" : new Intl.NumberFormat("en-IN").format(v));

export const dateTime = (v?: string | null) =>
  v ? new Date(v).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";

export const dateOnly = (v?: string | null) => (v ? new Date(v).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "—");

export const relative = (v?: string | null) => {
  if (!v) return "—";
  const s = (Date.now() - new Date(v).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)}d ago`;
  return dateOnly(v);
};

/** "member.role_changed" -> "Member role changed" */
export const humanizeAction = (a: string) => {
  const t = a.replace(/[._]/g, " ").replace(/\badmin\b/, "Admin:");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

export function downloadCsv(filename: string, rows: Record<string, unknown>[]) {
  if (!rows.length) return;
  const cols = Object.keys(rows[0]);
  const esc = (v: unknown) => {
    const s = v == null ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}
