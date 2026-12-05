// What is happening now: the ADK agent's steps (HLD section 4 step 5: "so the judges can see the
// agent working") and one tile per call, with its label, status, running transcript, the facts
// recorded live, and then its verified facts with their quotes.

import { Bot, CheckCircle2, Circle, Loader2, PhoneCall, ShieldCheck } from "lucide-react";
import { FACT_LABELS, OUTCOMES, STATUSES, TOOLS, answeredBy } from "../labels";
import { GOOD, HOLD, LIVE, type CallView, type Hint, type Step } from "../view";

export function AgentSteps({ steps }: { steps: Step[] }) {
  if (!steps.length) return null;
  return (
    <section className="panel steps">
      <h2><Bot size={16} /> Agent (Gemini, ADK)</h2>
      <ol>
        {steps.map((s, i) => (
          <li key={i} className={s.status}>
            {s.status === "done" ? <CheckCircle2 size={15} /> : <Loader2 className="spin" size={15} />}
            <span>{TOOLS[s.tool] ?? s.tool}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function CallTile({ call, hint }: { call: CallView; hint?: Hint }) {
  const verified = call.outcome != null;
  const live = LIVE.has(call.status) && !verified;
  return (
    <article className={`tile ${live ? "live" : ""} ${verified ? `done ${GOOD.has(call.outcome!) ? "ok" : "no"}` : ""}`}>
      <header>
        <PhoneCall size={15} />
        <h3>{call.kind === HOLD && <span className="kind">Hold call · </span>}{call.facility}</h3>
        <span className={`status ${call.status}`}>
          {live && <Circle size={8} fill="currentColor" />}
          {verified ? OUTCOMES[call.outcome!] ?? call.outcome : STATUSES[call.status] ?? call.status}
        </span>
      </header>
      <p className={`who ${call.simulated ? "sim" : "real"}`}>{answeredBy(call.answeredBy, call.behaviour)}</p>
      {hint && (
        <p className="portal">Portal hint (not an answer): e-RaktKosh {hint.available ? `shows ${hint.units ?? "some"} unit${hint.units === 1 ? "" : "s"}` : "shows none"}
          {hint.age_min != null ? (hint.age_min === 0 ? ", live" : `, ${Math.round(hint.age_min / 60)} h old`) : ""}</p>
      )}

      {verified ? (
        <div className="verified">
          <p className="badge"><ShieldCheck size={14} /> Checked against the call transcript</p>
          {call.facts.length === 0 && <p className="none">No fact confirmed.</p>}
          <dl>
            {call.facts.map((f) => (
              <div key={f.name}>
                <dt>{FACT_LABELS[f.name] ?? f.name}</dt>
                <dd>{f.value}<q>{f.quote}</q></dd>
              </div>
            ))}
          </dl>
          {call.notConfirmed.length > 0 && (
            <p className="unconfirmed">Not confirmed: {call.notConfirmed.map((n) => FACT_LABELS[n] ?? n).join(", ")}</p>
          )}
        </div>
      ) : (
        call.liveFacts.length > 0 && (
          <ul className="livefacts">
            {call.liveFacts.map((f, i) => <li key={i}>{FACT_LABELS[f.name] ?? f.name}: {f.value}</li>)}
          </ul>
        )
      )}

      {call.lines.length > 0 && (
        <details className="transcript" open={live}>
          <summary>Transcript ({call.lines.length} lines)</summary>
          <ol>
            {call.lines.map((l, i) => (
              <li key={i} className={l.speaker}><b>{l.speaker === "agent" ? "LifeCall" : "Blood bank"}</b>{l.text}</li>
            ))}
          </ol>
        </details>
      )}
    </article>
  );
}
