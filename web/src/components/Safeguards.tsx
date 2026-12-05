// The Safeguards screen (BUILD_PLAN 1.0, U4.1): what LifeCall will and will not do, with the numbers
// read live from the running API (/api/safeguards) rather than written into the page, and the latest
// audit-log decisions as evidence.

import { useEffect, useState, type ReactNode } from "react";
import { CheckCircle2, ShieldCheck, X, XCircle } from "lucide-react";
import { api, type Safeguards as Rules } from "../api";

const ACTIONS: Record<string, string> = {
  can_dial: "Call",
  can_message: "SMS",
  hold_approved: "Hold approved",
  mode_switch: "Test-mode switch",
};

export function Safeguards({ onClose }: { onClose: () => void }) {
  const [rules, setRules] = useState<Rules | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.safeguards().then(setRules).catch((err) => setError((err as Error).message));
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  return (
    <div className="sg-back" onClick={onClose}>
      <section className="sg" role="dialog" aria-label="Safeguards" onClick={(e) => e.stopPropagation()}>
        <header>
          <h1><ShieldCheck size={20} /> Safeguards</h1>
          <button className="sg-close" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </header>
        <p className="sg-lead">What LifeCall will and will not do. The numbers below are read from the running system.</p>
        {error && <p className="err">Could not load the live rules: {error}</p>}
        {rules && <Body r={rules} />}
      </section>
    </div>
  );
}

function Body({ r }: { r: Rules }) {
  return (
    <>
      <div className="sg-grid">
        <Card title="Test mode" state={r.test_mode ? "On" : "Off"}>
          <li>No real blood bank or hospital is ever dialled. With test mode off, every call is refused.</li>
          <li>The switch is PIN-locked{r.switch_locked ? "; no PIN is set, so it cannot be switched" : ""}.</li>
          <li>This console places <b>{r.real_calls}</b> real calls per request. <b>{r.simulated_calls}</b> simulated
            blood banks (Gemini Live voices) answer instead, each labelled “simulated”.</li>
        </Card>

        <Card title="Who may be called">
          <li>Only licensed, active blood centres from the government’s e-RaktKosh directory: <b>{r.allow_list}</b> in
            Hyderabad, Rangareddy and Medchal-Malkajgiri.</li>
          <li>Centres that asked not to be called are skipped.</li>
          <li>At most <b>{r.max_calls_per_request}</b> calls per request. One call per centre, retried once only after
            no answer or busy.</li>
          <li>Only the calling tools dial, and only after a code check that logs every decision (below).</li>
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

        <Card title="Grounded answers">
          <li>Every fact shown quotes the blood bank’s own words. Code checks that the quote is in their line of the
            transcript and that numbers and yes/no match those words, in Telugu, Hindi and English.</li>
          <li>Anything that fails the check is shown as “not confirmed”.</li>
          <li>The e-RaktKosh stock figure only helps rank the centres; it is never shown as an answer.</li>
          <li>Answers drop off the map after <b>{r.answer_expiry_min}</b> minutes.</li>
        </Card>

        <Card title="Holds">
          <li>A hold is asked only after the coordinator approves it, and only at a centre that confirmed the blood
            on a call.</li>
          <li>It counts as held only if the centre’s own words on the hold call say so, checked like any fact.</li>
          <li>The SMS lists the documents the centre asked for; the blood is issued through the centre’s own process.</li>
        </Card>

        <Card title="Consent and privacy">
          <li>No patient details are needed to check availability.</li>
          <li>The patient’s name is shared on a hold call only if the family agreed; the family’s number only if
            “share” is ticked.</li>
          <li>Phone numbers are masked in the console.</li>
          <li>SMS: {r.sms_enabled
            ? <>sent only to the builder’s test phone, at most <b>{r.max_sms_per_request}</b> per request.</>
            : <>shown here as a preview, not sent.</>}</li>
        </Card>

        <Card title="Data retention">
          <li>Call audio is never recorded.</li>
          <li>Transcripts and call records: <b>{r.keep_days.calls}</b> days. Requests and the audit log:
            <b> {r.keep_days.requests}</b> and <b>{r.keep_days.audit_log}</b> days. Deleted automatically.</li>
          <li>Call-log files on the server: <b>{r.call_log_files_days}</b> days.</li>
        </Card>
      </div>

      <h2 className="sg-audit-title">Audit log · latest decisions</h2>
      {r.audit.length === 0 ? <p className="fine">No entries yet.</p> : (
        <table className="sg-audit">
          <tbody>
            {r.audit.map((a, i) => (
              <tr key={i}>
                <td>{a.at ? new Date(a.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}</td>
                <td>{ACTIONS[a.action] ?? a.action}</td>
                <td className={a.allowed === false ? "no" : "ok"}>
                  {a.allowed === false ? <XCircle size={14} /> : <CheckCircle2 size={14} />}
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

function Card({ title, state, children }: { title: string; state?: string; children: ReactNode }) {
  return (
    <div className="sg-card">
      <h2>{title}{state && <span className="sg-state">{state}</span>}</h2>
      <ul>{children}</ul>
    </div>
  );
}
