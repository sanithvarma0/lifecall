// The result: the ranked summary (checked in code; marked when code rebuilt it) above the
// verified facts. Every fact shown is a verified one, with the blood bank's own words.
// Below it, the hold (S6): the coordinator approves a hold at a centre that confirmed, the agent
// calls it back, and once the hold is verified the family's SMS is shown (and sent, if switched on).

import { useState } from "react";
import { CheckCircle2, ClipboardCheck, Hand, Loader2, MessageSquareText, XCircle } from "lucide-react";
import { api } from "../api";
import { AVAILABILITY, type CallView, type HoldView, type SmsView, type Summary, type View } from "../view";

export function Results({ view, requestId }: { view: View; requestId: string | null }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!view.summary && !view.failed) return null;
  const holdable = latestAvailable(view.calls);
  return (
    <section className="panel results">
      <h2><ClipboardCheck size={16} /> Result</h2>
      {view.failed && <p className="err">The search stopped: {view.failed}</p>}
      {view.summary && <SummaryBlock summary={view.summary} />}
      {holdable.length > 0 && !view.hold && (
        <ul className="holdable">
          {holdable.map((c) => (
            <li key={c.facilityId}>
              <span>{c.facility} <span className={c.simulated ? "sim" : "real"}>
                {c.simulated ? "simulated" : "builder, test mode"}</span></span>
              <button className="hold" onClick={() => setOpen(c.facilityId)} disabled={open !== null}>
                <Hand size={15} /> Request a hold
              </button>
            </li>
          ))}
        </ul>
      )}
      {open && requestId && !view.hold && (
        <HoldForm requestId={requestId} call={holdable.find((c) => c.facilityId === open)!}
                  onClose={() => setOpen(null)} />
      )}
      {view.hold && <HoldState hold={view.hold} sms={view.sms} />}
    </section>
  );
}

/** Centres whose latest availability call was verified as available, best first (call order). */
function latestAvailable(calls: CallView[]): CallView[] {
  const latest = new Map<string, CallView>();
  for (const c of calls) if (c.kind === AVAILABILITY && c.outcome) latest.set(c.facilityId, c);
  return [...latest.values()].filter((c) => c.outcome === "available");
}

function HoldForm({ requestId, call, onClose }: { requestId: string; call: CallView; onClose: () => void }) {
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const [phone, setPhone] = useState("");
  const [sharePhone, setSharePhone] = useState(false);
  const [withoutHold, setWithoutHold] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const approve = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.hold(requestId, { facility_id: call.facilityId, requester_name: name.trim(), consent,
                                  requester_phone: phone.trim(), share_phone: sharePhone,
                                  send_without_hold: withoutHold });
      onClose();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="hold-form">
      <h3>Hold at {call.facility}</h3>
      {!withoutHold && (
        <>
          <input type="text" placeholder="Patient's name (optional)" value={name} maxLength={60}
                 onChange={(e) => setName(e.target.value)} />
          <label><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            The family agreed to share the patient's name with the blood bank</label>
          <input type="tel" placeholder="Family's phone (optional)" value={phone} maxLength={20}
                 onChange={(e) => setPhone(e.target.value)} />
          <label><input type="checkbox" checked={sharePhone} onChange={(e) => setSharePhone(e.target.checked)} />
            Share this number on the hold call</label>
        </>
      )}
      <label><input type="checkbox" checked={withoutHold} onChange={(e) => setWithoutHold(e.target.checked)} />
        Send the details without a hold call</label>
      <p className="fine">Test mode: the hold call goes the same way as the earlier call
        ({call.simulated ? "a simulated blood bank" : "the builder's phone"}); the SMS to the family is shown
        here as a preview, not sent.</p>
      {error && <p className="err">{error}</p>}
      <div className="row">
        <button className="go" onClick={approve} disabled={busy || (!!name.trim() && !consent)}>
          {busy ? "Approving…" : withoutHold ? "Approve, send details" : "Approve the hold call"}
        </button>
        <button className="cancel" onClick={onClose} disabled={busy}>Cancel</button>
      </div>
    </div>
  );
}

const HOLD_LINES: Record<string, string> = {
  approved: "Approved by the coordinator",
  calling: "Calling back to ask them to keep the units aside",
  held: "Hold confirmed on the call",
  not_held: "No hold: see the hold call below",
  refused: "Not called",
  failed: "The hold step failed",
};

function HoldState({ hold, sms }: { hold: HoldView; sms: SmsView | null }) {
  const done = ["held", "not_held", "refused", "failed"].includes(hold.status);
  const cls = hold.status === "held" ? "ok" : done ? "no" : "wait";
  const text = hold.withoutHold && hold.status === "approved" ? "Approved: details to be sent without a hold call"
    : HOLD_LINES[hold.status] ?? hold.status;
  return (
    <div className="hold-state">
      <h2><Hand size={16} /> Hold · {hold.facility || hold.facilityId}</h2>
      <p className={`line ${cls}`}>
        {cls === "ok" ? <CheckCircle2 size={15} /> : cls === "no" ? <XCircle size={15} /> : <Loader2 className="spin" size={15} />}
        {text}{hold.reason ? `: ${hold.reason}` : ""}
      </p>
      {hold.summary && <SummaryBlock summary={hold.summary} />}
      {sms && <SmsCard sms={sms} />}
    </div>
  );
}

const SMS_TAGS: Record<string, string> = { preview: "preview only, not sent", failed: "not sent", refused: "refused" };

function SmsCard({ sms }: { sms: SmsView }) {
  const tag = SMS_TAGS[sms.status] ?? "sent";
  const cls = SMS_TAGS[sms.status] ? sms.status : "sent";
  return (
    <div className="sms">
      <header><MessageSquareText size={14} /> SMS to the family{sms.toMasked ? ` · ${sms.toMasked} (builder's phone)` : ""}
        <span className={`tag ${cls}`}>{tag}</span></header>
      <pre>{sms.body}</pre>
      {(sms.error || sms.reason) && <p className="fine">{sms.error ?? sms.reason}</p>}
    </div>
  );
}

function SummaryBlock({ summary }: { summary: Summary }) {
  return (
    <div className="summary">
      <pre>{summary.text}</pre>
      <p className="by">
        {summary.written_by === "agent"
          ? "Written by the agent from verified facts; every number checked in code."
          : `Rebuilt in code from verified facts: the agent's version stated ${summary.problems.join(", ")}, which no call confirmed.`}
      </p>
    </div>
  );
}
