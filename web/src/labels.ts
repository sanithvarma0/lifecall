// Words the console shows. Codes match the back end (backend/sources/eraktkosh.py, config.yaml labels).

export const GROUPS: [string, string][] = [
  ["O-", "O negative"], ["O+", "O positive"], ["A-", "A negative"], ["A+", "A positive"],
  ["B-", "B negative"], ["B+", "B positive"], ["AB-", "AB negative"], ["AB+", "AB positive"],
  ["Oh-", "Bombay O negative"], ["Oh+", "Bombay O positive"],
];

export const COMPONENTS: [string, string][] = [
  ["PRBC", "Packed red cells (PRBC)"], ["whole_blood", "Whole blood"], ["platelets_sdp", "Platelets, SDP"],
  ["platelets_rdp", "Platelets, RDP"], ["ffp", "Fresh frozen plasma"], ["cryo", "Cryoprecipitate"],
];

export const LANGUAGES: [string, string][] = [["te", "Telugu"], ["hi", "Hindi"], ["en", "English"]];

export const label = (pairs: [string, string][], code: string | null | undefined) =>
  pairs.find(([c]) => c === code)?.[1] ?? code ?? "";

export const FACT_LABELS: Record<string, string> = {
  available: "In stock",
  units: "Units",
  hold_possible: "Will hold",
  hold_until: "Hold until",
  documents: "Bring",
  contact_person: "Spoke to",
  charges_mentioned: "Charges mentioned",
  referred_to: "Suggested instead",
  conditions: "Condition",
  hold_confirmed: "Will keep aside",
  units_held: "Units kept aside",
};

export const OUTCOMES: Record<string, string> = {
  available: "Available",
  not_available: "Not available",
  call_back_later: "Call back later",
  wrong_number: "Wrong number",
  declined: "Would not say",
  no_answer: "No answer",
  unclear: "Unclear",
  hold_confirmed: "Hold confirmed",
  hold_refused: "Hold refused",
};

export const STATUSES: Record<string, string> = {
  queued: "Queued",
  dialling: "Dialling",
  in_progress: "On the call",
  ended: "Call ended",
  verifying: "Checking against the transcript",
  verified: "Verified",
  no_answer: "No answer",
  busy: "Busy",
  failed: "Failed",
};

export const TOOLS: Record<string, string> = {
  find_facilities: "Finding licensed blood centres nearby",
  fetch_stock_hints: "Reading e-RaktKosh stock (hint only)",
  rank_facilities: "Ranking the centres",
  place_calls_batch: "Placing the calls in parallel",
  wait_for_results: "Waiting for verified answers",
  request_hold: "Calling back to ask for a hold",
  notify_requester: "Sending the family the details by SMS",
};

export const BEHAVIOURS: Record<string, string> = {
  as_portal: "answers as the portal shows",
  none_today: "none today",
  one_unit_needs_form: "one unit, needs a form",
  busy_call_back: "busy, call back",
  switch_to_hindi: "switches to Hindi",
  no_answer: "does not answer",
  hold_agrees: "agrees to hold",
  hold_refuses: "units just issued",
};

export function answeredBy(answered: string | undefined, behaviour?: string | null): string {
  if (answered === "builder_test_mode") return "Answered by builder (test mode)";
  return `Simulated blood bank${behaviour ? ` · ${BEHAVIOURS[behaviour] ?? behaviour}` : ""}`;
}

export function mmss(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
