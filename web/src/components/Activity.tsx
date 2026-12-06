// What is happening: the ADK agent's steps (one tap away, for judges: HLD section 4 step 5), and one
// bento tile per centre. A tile leads with the answer in the blood bank's own words (Principle 1:
// proof before reassurance), then the other verified facts, then the call itself, with the quoted
// words marked in the transcript.

import type { ReactNode } from "react";
import { Bot, CheckCircle2, ChevronDown, Loader2, ShieldCheck } from "lucide-react";
import { BEHAVIOURS, FACT_LABELS, OUTCOMES, STATUSES, TOOLS, answeredBy, scriptLang } from "../labels";
import { LIVE, type CallView, type Hint, type Step, type Summary, type VerifiedFact } from "../view";

/** For judges, one tap away: the agent's steps, its ranked summary (checked in code) and how long the
 *  first confirmed answer took. Nothing here is needed to act on the answer. */
export function AgentSteps({ steps, notices, requestId, summary, after, first }: {
  steps: Step[]; notices: string[]; requestId: string; summary: Summary | null; after: Summary | null; first: string | null;
}) {
  if (!steps.length && !notices.length) return null;
  const running = steps.findLast((s) => s.status !== "done");
  const by = (s: Summary) => s.written_by === "agent"
    ? "Written by the agent from verified facts; every number checked in code."
    : `Rebuilt in code from verified facts: the agent’s version stated ${s.problems.join(", ")}, which no call confirmed.`;
  return (
    <details className="agent glass">
      <summary>
        <Bot size={18} aria-hidden />
        <span>How LifeCall did this <small>· Gemini, ADK</small></span>
        <ChevronDown className="chev" size={18} aria-hidden />
      </summary>
      {running && <p className="sr-only">Now: {TOOLS[running.tool] ?? running.tool}</p>}
      {first && <p className="first">First confirmed answer after <span className="num">{first}</span>.</p>}
      <ol>
        {steps.map((s, i) => (
          <li key={i} className={s.status}>
            {s.status === "done" ? <CheckCircle2 size={16} aria-hidden /> : <Loader2 className="spin" size={16} aria-hidden />}
            <span>{TOOLS[s.tool] ?? s.tool}</span>
          </li>
        ))}
      </ol>
      {notices.map((n, i) => <p key={i} className="notice">{n}</p>)}
      {(summary || after) && (
        <div className="ranked">
          <h3>The agent’s ranked summary</h3>
          {summary && <><pre>{summary.text}</pre><p className="by">{by(summary)}</p></>}
          {after && <><pre>{after.text}</pre><p className="by">{by(after)}</p></>}
        </div>
      )}
      <p className="ref">Reference: {requestId}</p>
    </details>
  );
}

type Tone = "calling" | "ok" | "no" | "idle";

function tone(call: CallView): Tone {
  if (call.outcome == null) return LIVE.has(call.status) ? "calling" : "idle";
  if (call.outcome === "available" || call.outcome === "hold_confirmed") return "ok";
  if (call.outcome === "not_available" || call.outcome === "hold_refused") return "no";
  return "idle";
}

/** The fact a tile leads with, and the words it reads as. */
function headline(call: CallView): { text: string; fact: VerifiedFact | null } {
  const find = (n: string) => call.facts.find((f) => f.name === n) ?? null;
  if (call.outcome === "available") {
    const units = find("units");
    const n = units ? Number(units.value) : NaN;
    if (units) return { text: Number.isFinite(n) ? `${n} unit${n === 1 ? "" : "s"} in stock` : `${units.value} in stock`, fact: units };
    return { text: "In stock", fact: find("available") };
  }
  if (call.outcome === "not_available") return { text: "None in stock", fact: find("available") };
  if (call.outcome === "hold_confirmed") {
    const held = find("units_held");
    return { text: held ? `Keeping ${held.value} aside` : "Keeping it aside", fact: held ?? find("hold_confirmed") };
  }
  if (call.outcome) return { text: OUTCOMES[call.outcome] ?? call.outcome, fact: null };
  return { text: STATUSES[call.status] ?? call.status, fact: null };
}

export function Quote({ fact, caption }: { fact: VerifiedFact; caption?: string }) {
  return (
    <figure className="quote">
      <q lang={scriptLang(fact.quote)}>{fact.quote}</q>
      <figcaption><ShieldCheck size={14} aria-hidden /> {caption ?? "Their words, checked against the call"}</figcaption>
    </figure>
  );
}

function marked(text: string, quotes: string[]): ReactNode {
  const q = quotes.find((x) => x && text.includes(x));
  if (!q) return text;
  const i = text.indexOf(q);
  return <>{text.slice(0, i)}<mark>{q}</mark>{text.slice(i + q.length)}</>;
}

/** The centre's number, drawn like its pin on the map, so tile and pin read as one object. */
export function RankBadge({ rank, call }: { rank: number; call: CallView }) {
  if (!rank) return null;
  const t = tone(call);
  return <span className={`rank ${t === "calling" ? "live" : t} ${call.simulated ? "sim" : ""}`}
               title={`Pin ${rank} on the map`} aria-label={`Pin ${rank} on the map`}>{rank}</span>;
}

/** The other verified facts, each with the words that prove it. */
export function Facts({ facts }: { facts: VerifiedFact[] }) {
  if (!facts.length) return null;
  return (
    <dl className="facts">
      {facts.map((f) => (
        <div className="fact" key={f.name}>
          <dt>{FACT_LABELS[f.name] ?? f.name}</dt>
          <dd><span className="val">{f.value}</span><q lang={scriptLang(f.quote)}>{f.quote}</q></dd>
        </div>
      ))}
    </dl>
  );
}

/** The call itself, with the quoted words marked. */
export function Transcript({ call, label, open }: { call: CallView; label?: string; open?: boolean }) {
  if (!call.lines.length) return null;
  return (
    <details className="transcript" open={open}>
      <summary>{label ?? `Read the call (${call.lines.length} lines)`}</summary>
      <ol>
        {call.lines.map((l, i) => (
          <li key={i} className={l.speaker}>
            <b>{l.speaker === "agent" ? "LifeCall" : "Blood bank"}</b>
            <span lang={scriptLang(l.text)}>{l.speaker === "agent" ? l.text : marked(l.text, call.facts.map((f) => f.quote))}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

export function CentreTile({ call, rank = 0, hint, lead, focused, wide, compact, onFocus, title, children }: {
  call: CallView;
  /** After a centre keeps the units aside, the others shrink to name, answer and proof. */
  compact?: boolean;
  rank?: number;
  hint?: Hint;
  lead?: boolean;
  focused?: boolean;
  wide?: boolean;
  onFocus?: (facilityId: string | null) => void;
  title?: string;
  children?: ReactNode;
}) {
  const t = tone(call);
  const verified = call.outcome != null;
  const head = headline(call);
  // The pill and the headline already say whether they have it, so "In stock: yes" is not repeated.
  const said = call.outcome === "available" || call.outcome === "not_available";
  const rest = call.facts.filter((f) => f !== head.fact && !(said && f.name === "available"));
  const pillText = verified ? (OUTCOMES[call.outcome!] ?? call.outcome) : (STATUSES[call.status] ?? call.status);
  return (
    <article id={`centre-${call.facilityId}`} tabIndex={-1}
             className={`tile glass ${t === "calling" ? "live" : t} ${lead ? "lead" : ""} ${wide ? "open" : ""} ${compact ? "compact" : ""} ${focused ? "focus" : ""}`}
             onMouseEnter={() => onFocus?.(call.facilityId)} onMouseLeave={() => onFocus?.(null)}
             onFocus={() => onFocus?.(call.facilityId)}>
      <header className="tile-head">
        <RankBadge rank={rank} call={call} />
        <h3>{title ?? call.facility}</h3>
        <span className={`pill ${t}`}><span className="dot" aria-hidden />{pillText}</span>
      </header>
      <div className="tile-meta">
        <span className="tag-sim" title={call.behaviour ? `Simulation: ${BEHAVIOURS[call.behaviour] ?? call.behaviour}` : undefined}>
          {answeredBy(call.answeredBy)}
        </span>
        {hint && !compact && (
          <span className="portal">Portal hint, not an answer: e-RaktKosh {hint.available ? `shows ${hint.units ?? "some"} unit${hint.units === 1 ? "" : "s"}` : "shows none"}
            {hint.age_min != null ? (hint.age_min === 0 ? ", live" : `, ${Math.round(hint.age_min / 60)} h old`) : ""}</span>
        )}
      </div>

      {verified && <p className="headline">{head.text}</p>}
      {verified && head.fact && <Quote fact={head.fact} />}
      {verified && call.facts.length === 0 && <p className="unconfirmed">No fact was confirmed on this call.</p>}

      {verified && !compact && <Facts facts={rest} />}
      {verified && !compact && call.notConfirmed.length > 0 && (
        <p className="unconfirmed"><b>Not confirmed:</b> {call.notConfirmed.map((n) => FACT_LABELS[n] ?? n).join(", ")}</p>
      )}

      {!verified && call.liveFacts.length > 0 && (
        <ul className="livefacts">{call.liveFacts.map((f, i) => <li key={i}>{FACT_LABELS[f.name] ?? f.name}: {f.value}</li>)}</ul>
      )}

      {children}

      <Transcript call={call} open={t === "calling"} label={t === "calling" ? "The call, live" : undefined} />
    </article>
  );
}
