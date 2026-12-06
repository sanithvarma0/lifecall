// The Safeguards screen (BUILD_PLAN 1.0, U4.1): what LifeCall will and will not do, with the numbers
// read live from the running API (/api/safeguards) rather than written into the page, and the latest
// audit-log decisions as evidence. A native modal dialog: focus moves in, Escape closes it, and the
// page behind is inert (critique F23). The builder's PIN switch for test mode sits in the first card.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { CheckCircle2, ShieldCheck, X, XCircle } from "lucide-react";
import { api, type Safeguards as Rules } from "../api";
import type { Mode } from "./TopBar";

const ACTIONS: Record<string, string> = {
  can_dial: "Call",
  can_message: "SMS",
  hold_approved: "Hold approved",
  mode_switch: "Test-mode switch",
};

export function Safeguards({ mode, onMode, onClose }: { mode: Mode | null; onMode: (m: Mode) => void; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const d = dialog.current;
    if (d && !d.open) d.showModal();
    api.safeguards().then(setRules).catch(() => setError("The live rules could not be loaded. Close this and try again."));
  }, []);

  return (
    <dialog ref={dialog} className="sg" aria-labelledby="sg-title" onClose={onClose}
            onClick={(e) => e.target === dialog.current && dialog.current?.close()}>
      <div className="sg-in">
        <header>
          <h1 id="sg-title"><ShieldCheck size={22} aria-hidden /> Safeguards</h1>
          <button className="btn btn-quiet close" onClick={() => dialog.current?.close()} aria-label="Close" autoFocus>
            <X size={18} />
          </button>
        </header>
        <p className="sg-lead">What LifeCall will and will not do. The numbers are read from the running system.</p>
        {error && <p className="err"><b>{error}</b></p>}
        {rules && <Body r={rules} mode={mode} onMode={onMode} />}
      </div>
    </dialog>
  );
}

function Body({ r, mode, onMode }: { r: Rules; mode: Mode | null; onMode: (m: Mode) => void }) {
  return (
    <>
      <div className="sg-hero">
        <b>{r.test_mode ? "Test mode is on. Unless you choose otherwise, no real blood bank or hospital is called." : "Test mode is off, so every call is refused."}</b>
        <p>By default <b>{r.simulated_calls}</b> simulated blood banks (Gemini Live voices) answer, and every one is
          labelled “Simulated blood bank”. Each plays a different situation (has stock, has none, will keep it aside),
          so the whole flow can be shown.</p>
        {r.judge?.enabled && (
          <p>For judges, “Who answers” offers two live tests. <b>Ring my phone</b>: your mobile rings as the top blood
            bank (at most {r.judge.phone_requests_per_number} a day per number, {r.judge.phone_requests_per_day} in all).
            {" "}<b>Real blood banks</b>: up to {r.judge.real_per_request} licensed centres are phoned with an AI’s
            enquiry that never claims a patient is waiting, never asks them to keep blood aside, and stops if they
            decline (at most {r.judge.real_live_max} ringing at once, {r.judge.real_requests_per_day} requests a day).</p>
        )}
        <Switch mode={mode} onMode={onMode} />
      </div>

      <div className="sg-grid">
        <Card title="Who may be called">
          <li>Only licensed, active blood centres from the government’s e-RaktKosh directory: <b>{r.allow_list}</b> in
            Hyderabad, Rangareddy and Medchal-Malkajgiri.</li>
          <li>Centres that asked not to be called are skipped.</li>
          <li>At most <b>{r.max_calls_per_request}</b> calls per request. One call per centre, retried once only after
            no answer or busy.</li>
          <li>Only the calling tools dial, and only after a code check that logs every decision (below).</li>
        </Card>

        <Card title="Grounded answers">
          <li>Every fact shown quotes the blood bank’s own words. Code checks that the quote is in their line of the
            transcript and that numbers and yes/no match those words, in Telugu, Hindi and English.</li>
          <li>Anything that fails the check is shown as “not confirmed”.</li>
          <li>The e-RaktKosh stock figure only helps rank the centres; it is never shown as an answer.</li>
          <li>Answers drop off the map after <b>{r.answer_expiry_min}</b> minutes.</li>
        </Card>

        <Card title="AI disclosure">
          <li>The caller is an AI assistant acting for the family. It never claims to be human and says it is an AI
            when asked:</li>
          <li className="sg-quote">
            <q lang="te">నేను పేషెంట్ కుటుంబం తరపున కాల్ చేస్తున్న ఏఐ అసిస్టెంట్ ని అండి.</q>
            <span>“I’m an AI assistant calling on behalf of the patient’s family.” (simulated call, 6 Dec)</span>
          </li>
          <li>It never negotiates price (it only notes a charge they mention), never gives medical advice and never
            suggests another blood group or component.</li>
        </Card>

        <Card title="Keeping units aside">
          <li>LifeCall asks a centre to keep the units aside only after you approve it, and only at a centre that
            confirmed the blood on a call.</li>
          <li>It counts as kept aside only if the centre’s own words on that call say so, checked like any fact.</li>
          <li>The SMS lists the documents the centre asked for; the blood is issued through the centre’s own process.</li>
        </Card>

        <Card title="Consent and privacy">
          <li>No patient details are needed to check availability.</li>
          <li>The patient’s name is shared on the call only if you agree; your number only if you choose to share it.</li>
          <li>Phone numbers are masked on screen.</li>
          <li>SMS: {r.sms_enabled
            ? <>sent only to the builder’s test phone, at most <b>{r.max_sms_per_request}</b> per request.</>
            : <>shown on screen as a preview, not sent.</>}</li>
        </Card>

        <Card title="Data retention">
          <li>Call audio is never recorded.</li>
          <li>Transcripts and call records: <b>{r.keep_days.calls}</b> days. Requests and the audit log:
            <b> {r.keep_days.requests}</b> and <b>{r.keep_days.audit_log}</b> days. Deleted automatically.</li>
          <li>Call-log files on the server: <b>{r.call_log_files_days}</b> days.</li>
        </Card>
      </div>

      <h2 className="sg-audit-title">Audit log · latest decisions, all requests</h2>
      {r.audit.length === 0 ? <p className="sg-lead">No entries yet.</p> : (
        <table className="sg-audit">
          <thead><tr><th>When</th><th>Action</th><th>Decision</th><th>Detail</th></tr></thead>
          <tbody>
            {r.audit.map((a, i) => (
              <tr key={i}>
                <td>{a.at ? new Date(a.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""}</td>
                <td>{ACTIONS[a.action] ?? a.action}</td>
                <td className={a.allowed === false ? "no" : "ok"}>
                  {a.allowed === false ? <XCircle size={14} aria-hidden /> : <CheckCircle2 size={14} aria-hidden />}
                  {a.allowed === false ? "refused" : a.preview_only ? "preview" : "allowed"}
                </td>
                <td>{a.facility}{a.mode ? ` · ${a.mode}` : ""}{a.reason ? ` · ${a.reason}` : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

function Switch({ mode, onMode }: { mode: Mode | null; onMode: (m: Mode) => void }) {
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  if (!mode) return null;
  if (mode.switch_locked) return <p className="sg-switch">The switch is locked: no PIN is set on the server, so test mode cannot be turned off.</p>;
  const flip = async () => {
    try {
      onMode({ ...mode, ...(await api.setMode(!mode.test_mode, pin)) });
      setPin("");
      setError("");
    } catch {
      setError("That PIN was not accepted.");
    }
  };
  return (
    <details className="sg-switch">
      <summary>Builder’s switch (PIN)</summary>
      <p>Even with test mode off, this prototype dials no real facility.</p>
      <div className="row">
        <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)}
               placeholder="PIN" aria-label="PIN" />
        <button className="btn btn-quiet" onClick={flip} disabled={!pin}>
          Turn test mode {mode.test_mode ? "off" : "on"}
        </button>
      </div>
      {error && <p className="hint-amber">{error}</p>}
    </details>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="sg-card">
      <h2>{title}</h2>
      <ul>{children}</ul>
    </div>
  );
}
