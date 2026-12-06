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

// One line each, for a family member who has only the doctor's words (critique F30).
export const COMPONENT_HELP: Record<string, string> = {
  PRBC: "Red cells with most of the plasma removed; the usual ask after blood loss or for anaemia.",
  whole_blood: "Blood as donated, nothing separated.",
  platelets_sdp: "Platelets from one donor by machine (single donor platelets); one bag is a full dose.",
  platelets_rdp: "Platelets separated from ordinary donations (random donor platelets); several bags make a dose.",
  ffp: "The liquid part of blood, frozen; helps blood clot.",
  cryo: "A concentrate made from plasma, rich in clotting factors.",
};

export const LANGUAGES: [string, string][] = [["te", "Telugu"], ["hi", "Hindi"], ["en", "English"]];

export const label = (pairs: [string, string][], code: string | null | undefined) =>
  pairs.find(([c]) => c === code)?.[1] ?? code ?? "";

export const FACT_LABELS: Record<string, string> = {
  available: "In stock",
  units: "Units",
  hold_possible: "Will hold",
  hold_until: "Kept aside for",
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
  fetch_stock_hints: "Reading the government portal's stock (a hint for ranking, not an answer)",
  rank_facilities: "Ranking the centres",
  place_calls_batch: "Placing the calls in parallel",
  wait_for_results: "Waiting for verified answers",
  request_hold: "Calling back to ask them to keep the units aside",
  notify_requester: "Preparing your SMS with the address and what to bring",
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

// Who answered. The simulated persona's script name stays out of the label (critique F7); it is
// kept for the tooltip and the Safeguards note on how the simulation works.
export function answeredBy(answered: string | undefined): string {
  if (answered === "builder_test_mode") return "Builder's phone (test mode)";
  if (answered === "judge_phone") return "Your phone (judge test)";
  if (answered === "real_facility") return "Real blood bank, called live";
  return "Simulated blood bank";
}

/** The script a quote is written in, so it gets the right lang attribute and font. */
export function scriptLang(text: string): "te" | "hi" | "en" {
  if (/[\u0C00-\u0C7F]/.test(text)) return "te";
  if (/[\u0900-\u097F]/.test(text)) return "hi";
  return "en";
}

export function mmss(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
