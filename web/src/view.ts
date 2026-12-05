// The request's state, built from its event stream alone (build/HLD.md section 7). A pure
// function, so a reload or a reconnect that replays the stream lands on the same screen.

import type { LcEvent } from "./api";

export interface Line { speaker: string; text: string; t: number }
export interface LiveFact { name: string; value: string; said_as: string }
export interface VerifiedFact { name: string; value: string; quote: string }

export interface CallView {
  callId: string;
  facilityId: string;
  facility: string;
  answeredBy: string;
  behaviour: string | null;
  status: string;
  lines: Line[];
  liveFacts: LiveFact[];
  outcome: string | null;
  summary: string;
  facts: VerifiedFact[];
  notConfirmed: string[];
  simulated: boolean;
  kind: string;
}

export interface Step { tool: string; status: string; at: string; result?: string }
export interface RankedRow { facility_id: string; name: string; score: number; reasons: string[] }
export interface Hint { available: boolean; units: number | null; age_min: number | null }
export interface Summary { text: string; written_by: string; agent_text: string | null; problems: string[] }
export interface HoldView {
  facilityId: string;
  facility: string;
  status: string; // approved | calling | held | not_held | refused | failed
  withoutHold: boolean;
  reason: string | null;
  summary: Summary | null;
}
export interface SmsView { status: string; toMasked: string; body: string; error: string | null; reason: string | null }

export const AVAILABILITY = "blood_bank_availability";
export const HOLD = "hold_request";
export const GOOD = new Set(["available", "hold_confirmed"]);

export interface View {
  status: string;
  failed: string | null;
  startedAt: string | null;
  steps: Step[];
  ranked: RankedRow[];
  hints: Record<string, Hint>;
  calls: CallView[];
  notices: string[];
  summary: Summary | null;
  firstConfirmedAt: string | null;
  hold: HoldView | null;
  sms: SmsView | null;
}

export const LIVE = new Set(["queued", "dialling", "in_progress", "ended", "verifying"]);

export function emptyView(): View {
  return { status: "", failed: null, startedAt: null, steps: [], ranked: [], hints: {}, calls: [], notices: [],
           summary: null, firstConfirmedAt: null, hold: null, sms: null };
}

function callOf(view: View, e: LcEvent): CallView {
  const id = (e.call_id ?? e.payload.call_id) as string;
  let call = view.calls.find((c) => c.callId === id);
  if (!call) {
    call = { callId: id, facilityId: e.payload.facility_id ?? "", facility: e.payload.facility ?? "", answeredBy: "",
             behaviour: null, status: "queued", lines: [], liveFacts: [], outcome: null, summary: "", facts: [],
             notConfirmed: [], simulated: false, kind: e.payload.kind ?? AVAILABILITY };
    view.calls.push(call);
  }
  return call;
}

export function apply(view: View, e: LcEvent): View {
  const p = e.payload;
  switch (e.type) {
    case "request.updated":
      if (p.status) view.status = p.status;
      if (p.status === "confirmed" && !view.startedAt) view.startedAt = e.at;
      if (p.status === "failed") view.failed = p.error ?? "the request failed";
      break;
    case "agent.step": {
      const last = view.steps.findLast((s) => s.tool === p.tool && s.status === "started");
      if (p.status === "done" && last) {
        last.status = "done";
        last.result = p.result;
      } else {
        view.steps.push({ tool: p.tool, status: p.status, at: e.at, result: p.result });
      }
      break;
    }
    case "ranking.updated":
      view.ranked = p.ranked ?? [];
      view.hints = p.hints ?? {};
      break;
    case "call.queued": {
      const call = callOf(view, e);
      call.answeredBy = p.answered_by ?? "";
      call.behaviour = p.behaviour ?? null;
      call.simulated = p.mode === "simulated";
      call.kind = p.kind ?? AVAILABILITY;
      break;
    }
    case "call.status": {
      const call = callOf(view, e);
      call.status = p.status;
      if (p.facility_id) call.facilityId = p.facility_id;
      break;
    }
    case "call.line":
      callOf(view, e).lines.push({ speaker: p.speaker, text: p.text, t: p.t });
      break;
    case "call.fact":
      callOf(view, e).liveFacts.push({ name: p.name, value: p.value, said_as: p.said_as });
      break;
    case "call.outcome": {
      const call = callOf(view, e);
      call.outcome = p.outcome;
      call.summary = p.summary ?? "";
      call.facts = p.facts ?? [];
      call.notConfirmed = p.not_confirmed ?? [];
      call.simulated = !!p.simulated;
      if (p.kind) call.kind = p.kind;
      if (p.outcome === "available" && !view.firstConfirmedAt) view.firstConfirmedAt = e.at;
      break;
    }
    case "call.refused":
      view.notices.push(`Not called: ${p.facility} (${p.reason})`);
      break;
    case "call.retry_scheduled":
      view.notices.push(`No answer from ${p.facility}: retrying in ${Math.round(p.in_s / 60)} min`);
      break;
    case "agent.summary":
      view.summary = { text: p.text, written_by: p.written_by ?? "agent", agent_text: p.agent_text ?? null,
                       problems: p.problems ?? [] };
      break;
    case "hold.status": {
      const hold: HoldView = view.hold ?? { facilityId: p.facility_id ?? "", facility: p.facility ?? "", status: "approved",
                                            withoutHold: false, reason: null, summary: null };
      if (p.facility_id) hold.facilityId = p.facility_id;
      if (p.facility) hold.facility = p.facility;
      if (p.send_without_hold) hold.withoutHold = true;
      if (p.status === "summary") {
        hold.summary = { text: p.text, written_by: p.written_by ?? "agent", agent_text: p.agent_text ?? null,
                         problems: p.problems ?? [] };
      } else {
        hold.status = p.status;
        if (p.reason || p.error) hold.reason = p.reason ?? p.error;
      }
      view.hold = hold;
      break;
    }
    case "sms.sent":
      view.sms = { status: p.status, toMasked: p.to_masked ?? "", body: p.body ?? "", error: p.error ?? null,
                   reason: p.reason ?? null };
      break;
  }
  return view;
}

export function buildView(events: LcEvent[]): View {
  return events.reduce(apply, emptyView());
}

export function kpis(view: View, now: number) {
  const live = view.calls.filter((c) => LIVE.has(c.status) && c.outcome == null).length;
  const confirmed = view.calls.filter((c) => c.kind === AVAILABILITY && c.outcome === "available").length;
  const start = view.startedAt ? Date.parse(view.startedAt) : null;
  const first = view.firstConfirmedAt ? Date.parse(view.firstConfirmedAt) : null;
  return {
    live, confirmed, called: view.calls.length,
    toFirst: start && first ? first - start : null,
    elapsed: start ? (view.summary ? null : now - start) : null,
  };
}
