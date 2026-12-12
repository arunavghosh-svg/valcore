"use client";
import Link from "next/link";
import { use, useState } from "react";
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { api, fmtDateTime, label } from "@/lib/api";
import { useApi, useMe } from "@/lib/hooks";
import { entityHref, useDirectory } from "@/components/gxp";
import { AIBadge, Badge, Button, Card, CardBody, CardHeader, ErrorNote, Field, PageHeader, Spinner, Textarea } from "@/components/ui";

const ITEMS_KEY: Record<string, string> = { urs_generation: "requirements", test_generation: "test_cases", risk_recommendation: "risks" };

export default function GenerationReview({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useMe();
  const { name } = useDirectory();
  const { data: g, error, reload } = useApi<any>(`/ai/generations/${id}`);
  const [selected, setSelected] = useState<number[] | null>(null);
  const [comment, setComment] = useState("");
  const [err, setErr] = useState<string | null>(null);
  if (error) return <ErrorNote error={error} />;
  if (!g) return <Spinner />;
  const key = ITEMS_KEY[g.task];
  const items: any[] = key ? g.output?.[key] ?? [] : [];
  const sel = selected ?? items.map((_, i) => i);
  const reviewable = g.status === "pending_review" && !!key && can("ai.review");
  const cc = g.citation_check ?? {};

  async function review(decision: string) {
    setErr(null);
    try {
      await api.post(`/ai/generations/${id}/review`, { decision, comment: comment || null, selected_indices: decision === "accept" ? sel : null });
      reload();
    } catch (e: any) { setErr(e.message); }
  }
  const toggle = (i: number) => setSelected(sel.includes(i) ? sel.filter((x) => x !== i) : [...sel, i].sort((a, b) => a - b));
  return (
    <div className="space-y-4">
      <PageHeader crumbs={<Link href="/ai" className="hover:underline">AI Copilot</Link>} title={<span className="flex items-center gap-2">{label(g.task)} <AIBadge /></span>}
        subtitle={<span className="flex flex-wrap items-center gap-2"><Badge>{g.status}</Badge> {g.engine} · {g.provider}/{g.model} · prompt {g.prompt_key} v{g.prompt_version} · {fmtDateTime(g.created_at)} by {name(g.requested_by)}</span>} />
      {g.status === "failed" && <ErrorNote error={`Generation failed: ${g.error}`} />}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {g.task === "completeness_check" && g.output?.checks && (
            <Card>
              <CardHeader title={`Completeness ${g.output.completeness_pct}% (${g.output.passed}/${g.output.total} checks)`} description="Deterministic rules over current records – informational, not an approval." />
              <CardBody className="space-y-1.5">
                {g.output.checks.map((c: any) => (
                  <div key={c.key} className="flex items-start gap-2 text-sm">{c.passed ? <CheckCircle2 size={15} className="mt-0.5 text-status-good" /> : c.severity === "major" ? <XCircle size={15} className="mt-0.5 text-status-critical" /> : <AlertTriangle size={15} className="mt-0.5 text-status-warning" />}<div><div>{c.label}</div><div className="text-xs text-slate-500">{c.detail}</div></div></div>
                ))}
              </CardBody>
            </Card>
          )}
          {g.task === "regulatory_qa" && g.output?.answer && (
            <Card><CardHeader title="Answer (advisory)" description={g.output.insufficient_sources ? "The model reported that the controlled sources are insufficient to answer fully." : "Answer constrained to retrieved controlled sources."} /><CardBody className="whitespace-pre-line text-sm">{g.output.answer}</CardBody></Card>
          )}
          {g.task === "consistency_check" && g.output?.findings && (
            <Card><CardHeader title="Review findings (advisory)" description={g.output.summary} /><CardBody className="space-y-2">
              {g.output.findings.map((f: any, i: number) => <div key={i} className="rounded border border-slate-200 p-2 text-sm"><Badge tone={f.severity === "major" ? "major" : undefined}>{f.severity}</Badge> <span className="text-xs text-slate-500">{f.location}</span><div>{f.issue}</div><div className="text-xs text-slate-600">Suggestion: {f.suggestion}</div></div>)}
            </CardBody></Card>
          )}
          {key && (
            <Card>
              <CardHeader title={`Suggested ${label(key)} (${items.length})`} description={reviewable ? "Select the suggestions to accept. Accepted items are created as DRAFT records flagged AI-assisted and still require normal review & approval." : undefined} />
              <CardBody className="space-y-2">
                {!items.length && <p className="text-sm text-slate-500">No items.</p>}
                {items.map((it, i) => (
                  <label key={i} className={`block rounded-md border p-3 text-sm ${sel.includes(i) && reviewable ? "border-violet-400 bg-violet-50/40" : "border-slate-200"}`}>
                    <div className="flex items-start gap-2">
                      {reviewable && <input type="checkbox" className="mt-1" checked={sel.includes(i)} onChange={() => toggle(i)} />}
                      <div className="flex-1">
                        <div className="font-medium">{it.title ?? it.hazard}</div>
                        {it.description && <div>{it.description}</div>}
                        {it.objective && <div className="text-xs">{it.objective}</div>}
                        {it.effect && <div className="text-xs">Effect: {it.effect} · Cause: {it.cause}</div>}
                        {it.suggested_controls && <div className="text-xs">Controls: {it.suggested_controls}</div>}
                        {it.acceptance_criteria && <div className="text-xs text-slate-600">Acceptance: {it.acceptance_criteria}</div>}
                        {it.steps && <ol className="ml-4 list-decimal text-xs text-slate-600">{it.steps.map((s: any, j: number) => <li key={j}>{s.instruction} → {s.expected}</li>)}</ol>}
                        <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-slate-500">
                          {it.category && <span>{label(it.category)}</span>}{it.criticality && <span>criticality {it.criticality}</span>}{it.test_type && <span>{it.test_type}</span>}
                          {(it.requirement_codes ?? it.related_requirement_codes)?.length > 0 && <span>reqs {(it.requirement_codes ?? it.related_requirement_codes).join(", ")}</span>}
                          {it.citations?.length > 0 && <span>cites {it.citations.join(", ")}</span>}
                        </div>
                        {it.rationale && <div className="mt-1 text-[11px] italic text-slate-500">{it.rationale}</div>}
                      </div>
                    </div>
                  </label>
                ))}
                {(g.output?.assumptions?.length > 0 || g.output?.open_questions?.length > 0) && (
                  <div className="grid gap-3 pt-2 text-xs md:grid-cols-2">
                    <div><div className="font-medium">Assumptions</div><ul className="list-disc pl-4">{(g.output.assumptions ?? []).map((a: string) => <li key={a}>{a}</li>)}</ul></div>
                    <div><div className="font-medium">Open questions</div><ul className="list-disc pl-4">{(g.output.open_questions ?? []).map((a: string) => <li key={a}>{a}</li>)}</ul></div>
                  </div>
                )}
              </CardBody>
            </Card>
          )}
          {reviewable && (
            <Card>
              <CardHeader title="Human review decision" />
              <CardBody className="space-y-3">
                <ErrorNote error={err} />
                <Field label="Review comment" hint="Mandatory when rejecting."><Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
                <div className="flex justify-end gap-2">
                  <Button variant="danger" onClick={() => review("reject")}>Reject</Button>
                  <Button onClick={() => review("accept")} disabled={!sel.length}>Accept {sel.length} as draft{sel.length === 1 ? "" : "s"}</Button>
                </div>
              </CardBody>
            </Card>
          )}
          {g.reviewed_at && (
            <Card><CardHeader title="Review record" /><CardBody className="space-y-1 text-sm">
              <div>{label(g.status)} by {name(g.reviewed_by)} at {fmtDateTime(g.reviewed_at)}</div>
              {g.review_comment && <div className="text-xs text-slate-600">“{g.review_comment}”</div>}
              {g.applied_records?.length > 0 && <div className="flex flex-wrap gap-2 pt-1 text-xs">{g.applied_records.map((r: any) => <Link key={r.id} href={entityHref(r.type, r.id)} className="rounded border border-slate-200 px-2 py-0.5 hover:border-brand-500">{r.code} (draft)</Link>)}</div>}
            </CardBody></Card>
          )}
        </div>
        <div className="space-y-4">
          <Card>
            <CardHeader title="Citation & grounding check" />
            <CardBody className="space-y-1 text-xs">
              {cc.passed === undefined ? <p className="text-slate-500">Not applicable.</p> : <>
                <div className="flex items-center gap-1 text-sm font-medium">{cc.passed ? <><CheckCircle2 size={14} className="text-status-good" /> Passed</> : <><AlertTriangle size={14} className="text-status-serious" /> Issues found</>}</div>
                {cc.note && <div>{cc.note}</div>}
                {cc.invalid_citations?.length > 0 && <div className="text-red-700">Removed invalid citations: {cc.invalid_citations.join(", ")}</div>}
                {cc.unverified_regulatory_mentions?.length > 0 && <div className="text-red-700">Regulatory references not found in sources (verify manually): {cc.unverified_regulatory_mentions.join("; ")}</div>}
                {cc.cited && <div>Cited: {cc.cited.join(", ") || "none"}</div>}
              </>}
              {g.confidence != null && <div className="pt-2">Confidence: <b>{Math.round(g.confidence * 100)}%</b> <span className="text-slate-500">– {g.confidence_basis}</span></div>}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={`Sources (${g.sources?.length ?? 0})`} description="Controlled, versioned sources supplied to the model." />
            <CardBody className="space-y-2">
              {(g.sources ?? []).map((s: any) => (
                <div key={s.source_id} className="rounded border border-slate-200 p-2 text-xs">
                  <div className="font-medium"><span className="text-violet-700">[{s.source_id}]</span> {s.reference}</div>
                  <div className="text-slate-500">{s.title} · {s.authority} · {s.source_version}</div>
                  {s.content_note && <div className="mt-1 text-[10px] italic text-slate-400">{s.content_note}</div>}
                </div>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
