import { describe, expect, it } from "vitest";
import type { LcEvent } from "./api";
import { buildView, centres, keptUntil, kpis, statusLine } from "./view";

let seq = 0;
const ev = (type: string, payload: Record<string, unknown>, at = "2026-12-05T09:00:00Z", call_id: string | null = null) =>
  ({ request_id: "r_1", seq: ++seq, type, payload, call_id, at }) as LcEvent;

describe("buildView", () => {
  const events = [
    ev("request.updated", { status: "confirmed" }, "2026-12-05T09:00:00Z"),
    ev("agent.step", { tool: "find_facilities", status: "started" }),
    ev("agent.step", { tool: "find_facilities", status: "done", result: "{}" }),
    ev("call.queued", { call_id: "c1", facility_id: "f1", facility: "Omega", mode: "simulated", answered_by: "simulated", behaviour: "as_portal" }),
    ev("call.status", { call_id: "c1", facility_id: "f1", status: "in_progress" }),
    ev("call.line", { call_id: "c1", speaker: "other", text: "ఉన్నాయి", t: 3 }, undefined, "c1"),
    ev("call.fact", { call_id: "c1", name: "units", value: "2", said_as: "రెండు" }, undefined, "c1"),
    ev("call.outcome", { call_id: "c1", outcome: "available", simulated: true, summary: "Available.",
                        facts: [{ name: "units", value: "2", quote: "రెండు ఉన్నాయి" }], not_confirmed: ["hold_until"] },
       "2026-12-05T09:01:30Z"),
    ev("agent.summary", { text: "1. Omega", written_by: "code", problems: ["2 hours"] }),
  ];
  const view = buildView(events);

  it("merges a tool's start and finish into one step", () => {
    expect(view.steps).toEqual([{ tool: "find_facilities", status: "done", at: "2026-12-05T09:00:00Z", result: "{}" }]);
  });

  it("builds each call from its events", () => {
    const call = view.calls[0];
    expect(call.facility).toBe("Omega");
    expect(call.simulated).toBe(true);
    expect(call.lines).toHaveLength(1);
    expect(call.liveFacts[0].value).toBe("2");
    expect(call.facts[0].quote).toBe("రెండు ఉన్నాయి");
    expect(call.notConfirmed).toEqual(["hold_until"]);
  });

  it("times the first confirmation from the request's start", () => {
    expect(kpis(view, Date.parse("2026-12-05T09:05:00Z"))).toMatchObject({ confirmed: 1, live: 0, toFirst: 90_000 });
  });

  it("keeps who wrote the summary and why", () => {
    expect(view.summary).toMatchObject({ written_by: "code", problems: ["2 hours"] });
  });
});

describe("the hold", () => {
  const events = [
    ev("call.queued", { call_id: "c1", facility_id: "f1", facility: "Omega", mode: "simulated", kind: "blood_bank_availability" }),
    ev("call.outcome", { call_id: "c1", outcome: "available", simulated: true, facts: [], not_confirmed: [] }),
    ev("hold.status", { facility_id: "f1", status: "approved", send_without_hold: false }),
    ev("hold.status", { facility_id: "f1", facility: "Omega", status: "calling" }),
    ev("call.queued", { call_id: "c2", facility_id: "f1", facility: "Omega", mode: "simulated", kind: "hold_request" }),
    ev("call.outcome", { call_id: "c2", outcome: "hold_confirmed", kind: "hold_request", simulated: true, facts: [],
                        not_confirmed: [] }),
    ev("hold.status", { facility_id: "f1", facility: "Omega", status: "held", outcome: "hold_confirmed" }),
    ev("sms.sent", { facility_id: "f1", status: "preview", to_masked: "+91987654****", body: "LifeCall (TEST…)" }),
    ev("hold.status", { status: "summary", text: "Omega will keep 2 units.", written_by: "agent", problems: [] }),
  ];
  const view = buildView(events);

  it("tracks the hold, its summary and the SMS", () => {
    expect(view.hold).toMatchObject({ facilityId: "f1", facility: "Omega", status: "held" });
    expect(view.hold?.summary?.text).toBe("Omega will keep 2 units.");
    expect(view.sms).toMatchObject({ status: "preview", toMasked: "+91987654****" });
  });

  it("does not count a hold call as a centre confirming", () => {
    expect(view.calls.map((c) => c.kind)).toEqual(["blood_bank_availability", "hold_request"]);
    expect(kpis(view, Date.parse("2026-12-05T09:05:00Z")).confirmed).toBe(1);
  });
});

describe("the status line and centre order", () => {
  const base = [
    ev("request.updated", { status: "confirmed" }),
    ev("call.queued", { call_id: "a", facility_id: "fa", facility: "Alpha", mode: "simulated" }),
    ev("call.queued", { call_id: "b", facility_id: "fb", facility: "Beta", mode: "simulated" }),
    ev("call.status", { call_id: "a", status: "in_progress" }),
    ev("call.status", { call_id: "b", status: "in_progress" }),
  ];

  it("says how many centres are being called", () => {
    expect(statusLine(buildView(base), "Kukatpally")).toEqual({ text: "Calling 2 blood centres", tone: "calling" });
  });

  it("puts a confirmed centre first and says it has the blood", () => {
    const view = buildView([...base,
      ev("call.outcome", { call_id: "b", outcome: "available", facts: [{ name: "units", value: "3", quote: "3 ఉన్నాయి" }] }),
      ev("call.outcome", { call_id: "a", outcome: "not_available", facts: [] }),
    ]);
    expect(centres(view).map((c) => c.facility)).toEqual(["Beta", "Alpha"]);
    expect(statusLine(view, "Kukatpally")).toEqual({ text: "1 centre has your blood.", tone: "ok" });
  });

  it("turns a verified hold length into a clock time", () => {
    expect(keptUntil("2 hours", "2026-12-05T20:46:00Z")).toBe(
      new Date(Date.parse("2026-12-05T22:46:00Z")).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    expect(keptUntil("till evening", "2026-12-05T20:46:00Z")).toBeNull();
  });
});

describe("judge test calls", () => {
  it("labels a real blood bank and a judge's phone, and never as simulated", async () => {
    const { answeredBy } = await import("./labels");
    const view = buildView([
      ev("call.queued", { call_id: "r1", facility_id: "f1", facility: "Omega", mode: "real", answered_by: "real_facility" }),
      ev("call.outcome", { call_id: "r1", facility_id: "f1", outcome: "available", simulated: false, facts: [], not_confirmed: [] }),
      ev("call.queued", { call_id: "j1", facility_id: "f2", facility: "CARE", mode: "real", answered_by: "judge_phone" }),
    ]);
    const [real, judge] = view.calls;
    expect([real.answeredBy, real.simulated, judge.answeredBy, judge.simulated])
      .toEqual(["real_facility", false, "judge_phone", false]);
    expect(answeredBy(real.answeredBy)).toBe("Real blood bank, called live");
    expect(answeredBy(judge.answeredBy)).toBe("Your phone (judge test)");
  });
});
