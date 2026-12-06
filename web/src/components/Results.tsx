// The answers, as a bento of centre tiles, best first. A centre that confirmed the blood offers two
// separate actions: ask it to keep the units aside (a call back, S6) or just send the details. Once
// a centre keeps them aside, the "Go here" card leads and takes that centre's calls into it: where,
// until when, what to bring, and the words that prove it; the other centres stay as tiles below.
// Each tile carries its pin's number. The agent's ranked summary (checked in code) sits last.

import { useState } from "react";
import { CheckCircle2, Hand, Loader2, MapPinned, MessageSquareText, Navigation, Plus, Send, XCircle } from "lucide-react";
import { api, type Pin } from "../api";
import { COMPONENTS, FACT_LABELS, GROUPS, label } from "../labels";
import { centres, holdCall, holdDone, keptUntil, rankOf, type CallView, type Summary, type View } from "../view";
import { CentreTile, Facts, Quote, RankBadge, Transcript } from "./Activity";

type Need = { group: string; component: string; units: number } | undefined;

export function Answers({ view, requestId, need, pins, focus, onFocus, onNew }: {
  view: View;
  requestId: string;
  need: Need;
  pins: Pin[];
  focus: string | null;
  onFocus: (id: string | null) => void;
  onNew: () => void;
}) {
  const [form, setForm] = useState<{ facilityId: string; kind: "hold" | "details" } | null>(null);
  const all = centres(view);
  const confirmed = all.filter((c) => c.outcome === "available");
  const hold = view.hold;
  const done = holdDone(view);
  // Once a centre has the units aside, the Go here card is the answer; it is not repeated as a tile.
  const list = done ? all.filter((c) => c.facilityId !== hold!.facilityId) : all;
  const lead = !done && list[0]?.outcome === "available" ? list[0].facilityId : null;
  const holdFailed = hold && ["not_held", "refused", "failed"].includes(hold.status);
  const proofCall = done ? null : holdCall(view);
  // Tiles share rows two by two on wide rails; an odd one out takes the whole row.
  const halves = list.filter((c) => !(c.facilityId === lead || form?.facilityId === c.facilityId));
  const lone = halves.length % 2 === 1 ? halves[halves.length - 1].callId : null;

  return (
    <>
      {!done && (
        <header className="answers-head glass">
          <h2>Answers</h2>
          <p>{list.length
            ? "Each answer shows the blood bank’s own words, checked against the call before it is shown."
            : "LifeCall is finding the nearest licensed centres. Answers appear here as each blood bank replies."}</p>
        </header>
      )}

      {view.failed && (
        <p className="err glass" role="alert"><b>The search stopped before it finished.</b>
          <small>Start a new request to try again. ({view.failed})</small></p>
      )}

      <div className="bento">
        {done && <GoHere view={view} pins={pins} onNew={onNew} />}
        {hold && !done && (
          <section className={`hold-status glass span ${holdFailed ? "no" : "calling"}`} aria-live="polite">
            <p className="line">
              {holdFailed ? <XCircle size={20} aria-hidden /> : <Loader2 className="spin" size={20} aria-hidden />}
              {holdFailed ? `${hold.facility || "The centre"} could not keep it aside.`
                : hold.withoutHold ? `Preparing the details for ${hold.facility || "the centre"}…`
                : `Calling ${hold.facility || "the centre"} back to ask them to keep it aside…`}
            </p>
            {holdFailed && hold.reason && <p>{hold.reason}</p>}
            {holdFailed && (
              <p>{confirmed.filter((c) => c.facilityId !== hold.facilityId).length
                ? `Also confirmed on a call: ${confirmed.filter((c) => c.facilityId !== hold.facilityId).map((c) => c.facility).join(", ")}. You can go there directly, or start a new request to ask again.`
                : "No other centre confirmed it. Start a new request to search again."}</p>
            )}
          </section>
        )}

        {list.map((c) => {
          // The server takes a hold only once the agent has finished the search (it answers 409 before).
          const available = !hold && c.outcome === "available";
          const canAct = available && !!view.summary && !view.failed;
          const open = form?.facilityId === c.facilityId;
          return (
            <CentreTile key={c.callId} call={c} rank={rankOf(view, c.facilityId)} hint={view.hints[c.facilityId]}
                        lead={c.facilityId === lead && !open}
                        wide={open || c.callId === lone} focused={focus === c.facilityId} onFocus={onFocus}>
              {canAct && !open && (
                <div className="tile-actions">
                  <button className="btn btn-go" onClick={() => setForm({ facilityId: c.facilityId, kind: "hold" })}>
                    <Hand size={18} aria-hidden /> Ask them to keep it aside
                  </button>
                  <button className="btn btn-quiet" onClick={() => setForm({ facilityId: c.facilityId, kind: "details" })}>
                    <Send size={16} aria-hidden /> Just send me the details
                  </button>
                </div>
              )}
              {available && !canAct && !view.failed && (
                <p className="status-sub">You can ask them to keep it aside as soon as the other calls finish.</p>
              )}
              {canAct && open && (
                <HoldForm requestId={requestId} call={c} need={need} kind={form!.kind} onClose={() => setForm(null)} />
              )}
            </CentreTile>
          );
        })}

        {proofCall && (
          <CentreTile call={proofCall} rank={rankOf(view, proofCall.facilityId)} title={`The call back · ${proofCall.facility}`} wide
                      focused={focus === proofCall.facilityId} onFocus={onFocus} />
        )}

        {(view.summary || hold?.summary) && <SummaryBlock summary={view.summary} after={hold?.summary ?? null} />}
      </div>
    </>
  );
}

function HoldForm({ requestId, call, need, kind, onClose }: {
  requestId: string; call: CallView; need: Need; kind: "hold" | "details"; onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [consent, setConsent] = useState(false);
  const [phone, setPhone] = useState("");
  const [sharePhone, setSharePhone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const details = kind === "details";
  const blocked = !details && !!name.trim() && !consent;

  const approve = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.hold(requestId, { facility_id: call.facilityId, requester_name: details ? "" : name.trim(),
                                  consent: details ? false : consent, requester_phone: details ? "" : phone.trim(),
                                  share_phone: details ? false : sharePhone, send_without_hold: details });
      onClose();
    } catch (err) {
      const msg = (err as Error).message;
      setError(msg.includes("session has ended")
        ? "This search has closed, so it can no longer call them back. Start a new request to ask again."
        : `That did not go through. Try again. (${msg})`);
      setBusy(false);
    }
  };

  const units = need ? `${need.units} units of ${label(GROUPS, need.group)} ${label(COMPONENTS, need.component).replace(/^\w/, (c) => c.toLowerCase())}` : "the units";
  return (
    <div className="hold-form">
      {details ? (
        <>
          <h4>Send me the details for {call.facility}</h4>
          <p>You get the address, a map link and what to bring. They are <b>not</b> asked to keep the units aside, so call
            them before you go. Test mode: the SMS is shown here as a preview, not sent.</p>
        </>
      ) : (
        <>
          <h4>Ask {call.facility} to keep {units} aside</h4>
          <p>LifeCall calls them back and asks them to keep the units for you. It costs nothing; they decide how long.
            Test mode: the call goes to the same simulated blood bank, and the SMS is shown here as a preview.</p>
          <label className="field-label">Patient’s name (optional, so they can keep it under that name)
            <input type="text" value={name} maxLength={60} autoComplete="off" onChange={(e) => setName(e.target.value)} />
          </label>
          {name.trim() && (
            <label className="check">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              I agree to share the patient’s name with the blood bank
            </label>
          )}
          {blocked && <p className="hint-amber">Tick the box to share the name, or clear the name to go on without it.</p>}
          <label className="field-label">Your phone number (optional)
            <input type="tel" value={phone} maxLength={20} autoComplete="tel" onChange={(e) => setPhone(e.target.value)} />
          </label>
          {phone.trim() && (
            <label className="check">
              <input type="checkbox" checked={sharePhone} onChange={(e) => setSharePhone(e.target.checked)} />
              Give them my number on the call
            </label>
          )}
        </>
      )}
      {error && <p className="err" role="alert"><b>{error}</b></p>}
      <div className="row">
        <button className={`btn ${details ? "btn-primary" : "btn-go"}`} onClick={approve} disabled={busy || blocked}>
          {busy ? <Loader2 className="spin" size={18} aria-hidden /> : details ? <Send size={16} aria-hidden /> : <Hand size={18} aria-hidden />}
          {details ? "Send the details" : "Call them back"}
        </button>
        <button className="btn btn-quiet" onClick={onClose} disabled={busy}>Cancel</button>
      </div>
    </div>
  );
}

/** Where to go and what to bring (Principle 4; critique F4). */
function GoHere({ view, pins, onNew }: { view: View; pins: Pin[]; onNew: () => void }) {
  const hold = view.hold!;
  const call = holdCall(view);
  const held = hold.status === "held";
  const availability = centres(view).find((c) => c.facilityId === hold.facilityId);
  const fact = (c: CallView | null | undefined, n: string) => c?.facts.find((f) => f.name === n);
  const units = fact(call, "units_held") ?? fact(availability, "units");
  const length = fact(call, "hold_until");
  const until = keptUntil(length?.value, call?.verifiedAt ?? null);
  const documents = fact(call, "documents") ?? fact(availability, "documents");
  const proof = held ? (fact(call, "hold_confirmed") ?? fact(call, "units_held")) : fact(availability, "available") ?? units;
  const sms = view.sms;
  const line = (prefix: string) => sms?.body.split("\n").find((l) => l.startsWith(prefix))?.slice(prefix.length).replace(/\.$/, "");
  // The SMS shortens long addresses with "..."; on screen, end at the last whole part instead.
  const raw = line("Address: ");
  const address = raw?.endsWith("...") ? raw.slice(0, raw.lastIndexOf(",", raw.length - 4)).trim() || raw : raw;
  const pin = pins.find((p) => p.id === hold.facilityId);
  const maps = pin ? `https://www.google.com/maps/dir/?api=1&destination=${pin.lat},${pin.lng}` : line("Map: ");
  const simulated = (call ?? availability)?.simulated;
  // Facts not already shown above (charges, for example), once each.
  const shown = new Set(["units", "available", "documents", "units_held", "hold_until", "hold_confirmed"]);
  const extra = [...(availability?.facts ?? []), ...(call?.facts ?? [])]
    .filter((f, i, all) => !shown.has(f.name) && all.findIndex((g) => g.name === f.name) === i);

  return (
    <section id={`centre-${hold.facilityId}`} tabIndex={-1} className="gohere glass span" aria-labelledby="gohere-title">
      <header className="gohere-head">
        {availability && <RankBadge rank={rankOf(view, hold.facilityId)} call={availability} />}
        <h2 id="gohere-title">Go to {hold.facility}</h2>
      </header>
      <p className="kept">
        <CheckCircle2 size={18} aria-hidden />
        {held
          ? `Kept aside for you${units ? `: ${units.value} unit${units.value === "1" ? "" : "s"}` : ""}${until ? `, until ${until}` : length ? `, for ${length.value}` : ""}`
          : "Available, but not kept aside. Call them before you go."}
      </p>
      {address && <p className="addr">{address}</p>}
      <div className="actions">
        {maps && (
          <a className="btn btn-primary" href={maps} target="_blank" rel="noopener noreferrer">
            <Navigation size={18} aria-hidden /> Open in Maps
          </a>
        )}
        {simulated && <span className="tag-sim">Simulated blood bank: this centre was not really called</span>}
      </div>
      <div className="bring">
        <h3>{FACT_LABELS.documents}</h3>
        <p className="val">{documents ? documents.value : "Ask the centre what to bring."}</p>
        {documents && <Quote fact={documents} caption="In their words, checked against the call transcript" />}
      </div>
      {proof && <Quote fact={proof} caption={held ? "What they said on the call back, checked against the transcript" : undefined} />}
      <Facts facts={extra} />
      <div className="calls">
        {availability && <Transcript call={availability} label={`Read the first call (${availability.lines.length} lines)`} />}
        {call && <Transcript call={call} label={`Read the call back (${call.lines.length} lines)`} />}
      </div>
      {sms && (
        <details className="sms-preview">
          <summary><MessageSquareText size={16} aria-hidden /> The SMS you would get ({sms.status === "preview" ? "preview, not sent" : sms.status})</summary>
          <pre>{sms.body}</pre>
          {sms.toMasked && <p className="to">To {sms.toMasked} (builder’s phone)</p>}
          {(sms.error || sms.reason) && <p className="to">{sms.error ?? sms.reason}</p>}
        </details>
      )}
      {!pin && !maps && <p className="addr"><MapPinned size={16} aria-hidden /> Map link not available for this centre.</p>}
      {/* On a phone this card comes first, so the way to start over is here too, not only at the page end. */}
      <button className="btn btn-quiet phone-only" onClick={onNew}><Plus size={16} aria-hidden /> New request</button>
    </section>
  );
}

function SummaryBlock({ summary, after }: { summary: Summary | null; after: Summary | null }) {
  const by = (s: Summary) => s.written_by === "agent"
    ? "Written by the agent (Gemini, ADK) from verified facts; every number checked in code."
    : `Rebuilt in code from verified facts: the agent’s version stated ${s.problems.join(", ")}, which no call confirmed.`;
  return (
    <details className="summary glass span">
      <summary>Read the agent’s ranked summary</summary>
      {summary && <><pre>{summary.text}</pre><p className="by">{by(summary)}</p></>}
      {after && <><pre>{after.text}</pre><p className="by">{by(after)}</p></>}
    </details>
  );
}
