"use client";
// Reusable UI primitives in the shadcn/ui style (Tailwind + composable components).
import { clsx, type ClassValue } from "clsx";
import { X } from "lucide-react";
import { forwardRef, useEffect } from "react";
import { twMerge } from "tailwind-merge";

export const cn = (...c: ClassValue[]) => twMerge(clsx(c));

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "default" | "outline" | "ghost" | "danger" | "secondary"; size?: "sm" | "md" };
export const Button = forwardRef<HTMLButtonElement, BtnProps>(({ className, variant = "default", size = "md", ...p }, ref) => (
  <button
    ref={ref}
    className={cn(
      "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:pointer-events-none disabled:opacity-50",
      size === "sm" ? "h-8 px-3 text-xs" : "h-9 px-4 text-sm",
      variant === "default" && "bg-brand-600 text-white hover:bg-brand-700",
      variant === "secondary" && "bg-slate-100 text-slate-900 hover:bg-slate-200",
      variant === "outline" && "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50",
      variant === "ghost" && "text-slate-700 hover:bg-slate-100",
      variant === "danger" && "bg-red-600 text-white hover:bg-red-700",
      className,
    )}
    {...p}
  />
));
Button.displayName = "Button";

export function Card({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-lg border border-slate-200 bg-white shadow-sm", className)} {...p} />;
}
export function CardHeader({ title, description, actions }: { title: React.ReactNode; description?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-3.5">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {description && <p className="mt-0.5 text-xs text-slate-500">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}
export const CardBody = ({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) => <div className={cn("p-5", className)} {...p} />;

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => (
  <input ref={ref} className={cn("h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-sm placeholder:text-slate-400 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500", className)} {...p} />
));
Input.displayName = "Input";

export const Textarea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...p }, ref) => (
  <textarea ref={ref} className={cn("w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500", className)} {...p} />
));
Textarea.displayName = "Textarea";

export function Select({ className, options, placeholder, ...p }: React.SelectHTMLAttributes<HTMLSelectElement> & { options: (string | { value: string; label: string })[]; placeholder?: string }) {
  return (
    <select className={cn("h-9 w-full rounded-md border border-slate-300 bg-white px-2 text-sm focus:border-brand-500 focus:outline-none", className)} {...p}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => (typeof o === "string" ? <option key={o} value={o}>{o.replace(/_/g, " ")}</option> : <option key={o.value} value={o.value}>{o.label}</option>))}
    </select>
  );
}

export function Field({ label, children, hint, className }: { label: string; children: React.ReactNode; hint?: string; className?: string }) {
  return (
    <label className={cn("block space-y-1", className)}>
      <span className="block text-xs font-medium text-slate-700">{label}</span>
      {children}
      {hint && <span className="block text-[11px] text-slate-500">{hint}</span>}
    </label>
  );
}

const STATUS: Record<string, string> = {
  approved: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", effective: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  completed: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", validated: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  reviewed: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", pass: "bg-emerald-50 text-emerald-700 ring-emerald-600/20", accepted: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  released: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  in_review: "bg-amber-50 text-amber-800 ring-amber-600/20", pending: "bg-amber-50 text-amber-800 ring-amber-600/20", pending_review: "bg-amber-50 text-amber-800 ring-amber-600/20",
  executed: "bg-amber-50 text-amber-800 ring-amber-600/20", in_validation: "bg-amber-50 text-amber-800 ring-amber-600/20", mitigation_required: "bg-orange-50 text-orange-800 ring-orange-600/20",
  partially_accepted: "bg-amber-50 text-amber-800 ring-amber-600/20", planned: "bg-sky-50 text-sky-700 ring-sky-600/20", in_progress: "bg-sky-50 text-sky-700 ring-sky-600/20",
  rejected: "bg-red-50 text-red-700 ring-red-600/20", fail: "bg-red-50 text-red-700 ring-red-600/20", failed: "bg-red-50 text-red-700 ring-red-600/20",
  requires_revalidation: "bg-red-50 text-red-700 ring-red-600/20", open: "bg-red-50 text-red-700 ring-red-600/20", critical: "bg-red-50 text-red-700 ring-red-600/20", major: "bg-orange-50 text-orange-800 ring-orange-600/20",
  superseded: "bg-slate-100 text-slate-600 ring-slate-500/20", obsolete: "bg-slate-100 text-slate-600 ring-slate-500/20", cancelled: "bg-slate-100 text-slate-600 ring-slate-500/20",
  voided: "bg-slate-100 text-slate-600 ring-slate-500/20", skipped: "bg-slate-100 text-slate-500 ring-slate-500/20", waiting: "bg-slate-100 text-slate-500 ring-slate-500/20",
};
export function Badge({ children, tone, className }: { children: React.ReactNode; tone?: string; className?: string }) {
  const key = (tone ?? (typeof children === "string" ? children : "")).toLowerCase();
  return <span className={cn("inline-flex items-center whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset", STATUS[key] ?? "bg-slate-50 text-slate-700 ring-slate-500/20", className)}>{typeof children === "string" ? children.replace(/_/g, " ") : children}</span>;
}

// Risk levels use the reserved status palette and always carry a text label.
const LEVEL: Record<string, string> = { low: "#0aac23", medium: "#fbb315", high: "#f18a59", critical: "#dc3c3d" };
export function RiskLevel({ level, score }: { level?: string | null; score?: number | null }) {
  if (!level) return <span className="text-xs text-slate-400">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-800">
      <span className="h-2.5 w-2.5 rounded-sm" style={{ background: LEVEL[level] ?? "#999" }} aria-hidden />
      {level}
      {score != null && <span className="text-slate-500">({score})</span>}
    </span>
  );
}
export const RISK_COLORS = LEVEL;

export function Table({ head, children, empty }: { head: React.ReactNode[]; children: React.ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 bg-slate-50/80 text-[11px] uppercase tracking-wide text-slate-500">
          <tr>{head.map((h, i) => <th key={i} className="whitespace-nowrap px-4 py-2 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
      {empty && <div className="px-4 py-10 text-center text-sm text-slate-500">No records found.</div>}
    </div>
  );
}
export const Td = ({ className, ...p }: React.TdHTMLAttributes<HTMLTableCellElement>) => <td className={cn("px-4 py-2.5 align-top text-slate-700", className)} {...p} />;

export function Dialog({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 pt-[8vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal className={cn("w-full rounded-lg bg-white shadow-xl", wide ? "max-w-4xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b px-5 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-slate-100" aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: string; count?: number }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)} className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm", value === t.key ? "border-brand-600 font-medium text-brand-700" : "border-transparent text-slate-600 hover:text-slate-900")}>
          {t.label}
          {t.count != null && <span className="ml-1.5 rounded bg-slate-100 px-1.5 text-[11px] text-slate-600">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions, crumbs }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; crumbs?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        {crumbs && <div className="mb-1 text-xs text-slate-500">{crumbs}</div>}
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error?: string | null }) {
  if (!error) return null;
  return <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{error}</div>;
}

export function Spinner() {
  return <div className="py-10 text-center text-sm text-slate-500">Loading…</div>;
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="flex items-center gap-2" title={`${value}%`}>
      <div className="h-1.5 w-full rounded-full bg-slate-100"><div className="h-1.5 rounded-full bg-brand-500" style={{ width: `${Math.min(100, value)}%` }} /></div>
      <span className="w-10 text-right text-xs tabular-nums text-slate-600">{value}%</span>
    </div>
  );
}

export function AIBadge() {
  return <span className="inline-flex items-center rounded bg-violet-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-violet-700 ring-1 ring-inset ring-violet-600/20" title="Created from AI-assisted content; human review and approval required">AI-assisted</span>;
}
