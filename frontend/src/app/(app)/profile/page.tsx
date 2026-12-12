"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { Button, Card, CardBody, CardHeader, ErrorNote, Field, Input, PageHeader } from "@/components/ui";

export default function Profile() {
  const { me, reload } = useMe();
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [mfa, setMfa] = useState<any>(null);
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      <PageHeader title="My account" subtitle={`${me?.user.full_name ?? ""} · ${me?.user.email ?? ""}`} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Change password" />
          <CardBody className="space-y-3">
            {msg && <div className="text-sm">{msg}</div>}
            <Field label="Current password"><Input type="password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
            <Field label="New password" hint="Min. 12 characters with upper, lower, digit and symbol; cannot reuse the current password."><Input type="password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
            <Button onClick={() => api.post("/auth/change-password", pw).then(() => setMsg("Password changed.")).catch((e) => setMsg(e.message))}>Change password</Button>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Multi-factor authentication (TOTP)" description="Once enabled, a code is required at login and when signing." />
          <CardBody className="space-y-3">
            <ErrorNote error={err} />
            {me?.user.mfa_enabled ? <p className="text-sm">MFA is <b>enabled</b> for your account.</p> : !mfa ? (
              <Button onClick={() => api.post("/auth/mfa/setup").then(setMfa).catch((e) => setErr(e.message))}>Set up authenticator</Button>
            ) : (
              <>
                <p className="text-sm">Add this account to your authenticator app using the secret or URI below, then confirm with a code.</p>
                <div className="rounded bg-slate-50 p-2 font-mono text-xs break-all">{mfa.secret}</div>
                <div className="rounded bg-slate-50 p-2 font-mono text-[10px] break-all text-slate-500">{mfa.otpauth_uri}</div>
                <Field label="Code from app"><Input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" /></Field>
                <Button onClick={() => api.post("/auth/mfa/enable", { code }).then(() => { setMfa(null); reload(); }).catch((e) => setErr(e.message))}>Enable MFA</Button>
              </>
            )}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
