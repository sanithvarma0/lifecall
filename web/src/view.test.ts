import { describe, expect, it } from "vitest";
import type { LcEvent } from "./api";
import { buildView, kpis } from "./view";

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
