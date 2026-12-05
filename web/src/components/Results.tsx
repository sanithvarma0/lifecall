// The result: the ranked summary (checked in code; marked when code rebuilt it) above the
// verified facts. Every fact shown is a verified one, with the blood bank's own words.

import { ClipboardCheck, Hand } from "lucide-react";
import type { Summary, View } from "../view";

export function Results({ view }: { view: View }) {
  if (!view.summary && !view.failed) return null;
  return (
    <section className="panel results">
      <h2><ClipboardCheck size={16} /> Result</h2>
      {view.failed && <p className="err">The search stopped: {view.failed}</p>}
      {view.summary && <SummaryBlock summary={view.summary} />}
      <button className="hold" disabled title="Arrives with the hold call (S6)">
        <Hand size={16} /> Request a hold
      </button>
    </section>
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
