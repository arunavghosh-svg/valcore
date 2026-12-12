"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorNote, Field, Input } from "@/components/ui";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [form, setForm] = useState({ organisation: "meridian", email: "", password: "", totp_code: "" });
  const [needTotp, setNeedTotp] = useState(false);
  const [error, setError] = useState<string | null>(params.get("reason"));
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/login", { ...form, totp_code: form.totp_code || null });
      router.replace("/dashboard");
    } catch (err: any) {
      if (/mfa|totp|authenticator/i.test(err.message)) setNeedTotp(true);
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="flex min-h-screen">
      <div className="hidden w-[44%] flex-col justify-between bg-brand-900 p-10 text-white lg:flex">
        <div className="flex items-center gap-2 text-lg font-semibold tracking-wide"><ShieldCheck className="text-brand-500" /> VALCORE</div>
        <div>
          <h1 className="text-3xl font-semibold leading-tight">GxP Validation Lifecycle Management</h1>
          <p className="mt-3 text-brand-100">Intelligent Validation. Continuous Assurance. Trusted Compliance.</p>
          <ul className="mt-8 space-y-2 text-sm text-slate-300">
            <li>• Risk-based CSV / CSA / CQV lifecycle with end-to-end traceability</li>
            <li>• Configurable approval workflows with 21 CFR Part 11-style electronic signatures</li>
            <li>• Hash-chained, append-only audit trail</li>
            <li>• Governed AI copilot – drafts only, humans approve</li>
          </ul>
        </div>
        <p className="text-xs text-slate-400">Using this software does not by itself make an organisation GxP compliant. The platform must be validated for its intended use by the regulated company.</p>
      </div>
      <div className="flex flex-1 items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm space-y-4">
          <div>
            <h2 className="text-xl font-semibold">Sign in</h2>
            <p className="text-sm text-slate-500">Use your organisation identifier and credentials.</p>
          </div>
          <ErrorNote error={error} />
          <Field label="Organisation"><Input value={form.organisation} onChange={set("organisation")} required autoComplete="organization" /></Field>
          <Field label="Email"><Input type="email" value={form.email} onChange={set("email")} required autoComplete="username" /></Field>
          <Field label="Password"><Input type="password" value={form.password} onChange={set("password")} required autoComplete="current-password" /></Field>
          {needTotp && <Field label="Authenticator code"><Input inputMode="numeric" value={form.totp_code} onChange={set("totp_code")} autoComplete="one-time-code" /></Field>}
          <Button className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
          <div className="rounded-md border border-dashed border-slate-300 bg-white p-3 text-xs text-slate-600">
            <div className="font-medium text-slate-800">Synthetic demo organisation</div>
            Organisation <code>meridian</code>, e.g. <code>val.manager@meridian.example</code>, <code>qa.manager@meridian.example</code>, <code>admin@meridian.example</code>. Demo password is in the README.
          </div>
        </form>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
