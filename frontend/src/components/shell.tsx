"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  Activity, AlertTriangle, BarChart3, Boxes, CheckSquare, ClipboardCheck, ClipboardList, Cpu, Database, FileText, FlaskConical,
  GitBranch, GitPullRequestArrow, Inbox, LayoutDashboard, LogOut, Network, RefreshCw, Settings, ShieldAlert, ShieldCheck, Sparkles, Truck, Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { cn } from "@/components/ui";

type Item = { href: string; label: string; icon: any; perm?: string; phase?: string };
const NAV: { group: string; items: Item[] }[] = [
  { group: "Overview", items: [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard.read" },
    { href: "/approvals", label: "My Approvals", icon: Inbox },
  ] },
  { group: "Validation", items: [
    { href: "/projects", label: "Validation Projects", icon: ClipboardList, perm: "project.read" },
    { href: "/systems", label: "System Inventory", icon: Database, perm: "system.read" },
    { href: "/assessments", label: "GxP Assessment", icon: ClipboardCheck, perm: "assessment.read" },
    { href: "/risk", label: "Risk Management", icon: ShieldAlert, perm: "risk.read" },
    { href: "/requirements", label: "Requirements", icon: CheckSquare, perm: "requirement.read" },
    { href: "/documents", label: "Documents", icon: FileText, perm: "document.read" },
    { href: "/tests", label: "Test Management", icon: FlaskConical, perm: "test.read" },
    { href: "/traceability", label: "Traceability", icon: Network, perm: "trace.read" },
  ] },
  { group: "Quality events", items: [
    { href: "/deviations", label: "Deviations & CAPA", icon: AlertTriangle, perm: "deviation.read", phase: "partial" },
    { href: "/change-control", label: "Change Control", icon: GitPullRequestArrow, phase: "P3" },
    { href: "/dira", label: "Data Integrity (DIRA)", icon: GitBranch, phase: "partial" },
    { href: "/suppliers", label: "Supplier Assessment", icon: Truck, phase: "P3" },
    { href: "/periodic-review", label: "Periodic Review", icon: RefreshCw, phase: "P4" },
    { href: "/cqv", label: "CQV / Equipment", icon: Wrench, phase: "P4" },
  ] },
  { group: "Intelligence", items: [
    { href: "/ai", label: "AI Copilot", icon: Sparkles, perm: "ai.use" },
    { href: "/reports", label: "Reports", icon: BarChart3 },
  ] },
  { group: "Governance", items: [
    { href: "/audit", label: "Audit Trail", icon: Activity, perm: "audit.read" },
    { href: "/admin", label: "Administration", icon: Settings },
  ] },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { me, can } = useMe();
  const tasks = useApi<any[]>(me ? "/workflows/my-tasks" : null, [path]);
  useIdleWarning(me?.idle_timeout_minutes ?? 30);

  async function logout() {
    await api.post("/auth/logout").catch(() => {});
    router.replace("/login");
  }
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col overflow-y-auto bg-brand-900 text-slate-300 md:flex">
        <Link href="/dashboard" className="flex items-center gap-2 px-5 py-4 text-white">
          <ShieldCheck size={22} className="text-brand-500" />
          <div>
            <div className="text-sm font-semibold tracking-[0.18em]">VALCORE</div>
            <div className="text-[10px] text-slate-400">GxP Validation Lifecycle</div>
          </div>
        </Link>
        <nav className="flex-1 space-y-4 px-3 pb-6">
          {NAV.map((g) => (
            <div key={g.group}>
              <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">{g.group}</div>
              {g.items.filter((i) => !i.perm || can(i.perm) || !me).map((i) => {
                const active = path === i.href || path.startsWith(i.href + "/");
                return (
                  <Link key={i.href} href={i.href} className={cn("flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px]", active ? "bg-white/10 text-white" : "hover:bg-white/5 hover:text-white")}>
                    <i.icon size={15} className="shrink-0" />
                    <span className="flex-1 truncate">{i.label}</span>
                    {i.href === "/approvals" && !!tasks.data?.length && <span className="rounded bg-amber-400 px-1.5 text-[10px] font-semibold text-slate-900">{tasks.data.length}</span>}
                    {i.phase && <span className="rounded border border-slate-600 px-1 text-[9px] uppercase text-slate-400" title={i.phase === "partial" ? "Partially implemented" : `Planned – roadmap ${i.phase}`}>{i.phase}</span>}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center justify-between border-b border-slate-200 bg-white/95 px-6 backdrop-blur">
          <div className="flex items-center gap-2 text-sm">
            <Boxes size={15} className="text-slate-400" />
            <span className="font-medium text-slate-800">{me?.tenant.name ?? "…"}</span>
          </div>
          <div className="flex items-center gap-4 text-sm">
            {me && (
              <Link href="/profile" className="text-right leading-tight hover:text-brand-700">
                <div className="font-medium text-slate-800">{me.user.full_name}</div>
                <div className="text-[11px] text-slate-500">{me.user.roles.map((r) => r.replace(/_/g, " ")).join(", ")}</div>
              </Link>
            )}
            <button onClick={logout} className="rounded p-1.5 text-slate-500 hover:bg-slate-100" title="Sign out" aria-label="Sign out"><LogOut size={16} /></button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 p-6">{children}</main>
        <footer className="border-t border-slate-200 px-6 py-2 text-[11px] text-slate-400">
          VALCORE supports, but does not by itself establish, GxP compliance. All AI output is advisory and requires human review. <Cpu size={10} className="inline" />
        </footer>
      </div>
    </div>
  );
}

/** Client-side idle reminder; the server enforces the idle timeout independently. */
function useIdleWarning(minutes: number) {
  const last = useRef(Date.now());
  const [, force] = useState(0);
  useEffect(() => {
    const bump = () => (last.current = Date.now());
    ["mousemove", "keydown", "click"].forEach((e) => window.addEventListener(e, bump));
    const t = setInterval(() => {
      if (Date.now() - last.current > minutes * 60_000) window.location.href = "/login?reason=Session%20timed%20out%20due%20to%20inactivity";
      force((x) => x + 1);
    }, 30_000);
    return () => {
      ["mousemove", "keydown", "click"].forEach((e) => window.removeEventListener(e, bump));
      clearInterval(t);
    };
  }, [minutes]);
}
