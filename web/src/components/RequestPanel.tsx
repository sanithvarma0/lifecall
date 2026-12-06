// The request (HLD section 4 steps 1-2): speak or type it, Gemini reads it, the fields show as
// chips that can be corrected (the area too), the place shows on the map, the console reads it
// back, and nothing is called until Confirm.

import { useEffect, useRef, useState } from "react";
import { Check, Loader2, Mic, PhoneCall, Search, Send, Square, TriangleAlert } from "lucide-react";
import { api, type Confirmed, type Intake, type Lang } from "../api";
import { COMPONENT_HELP, COMPONENTS, GROUPS, LANGUAGES, label } from "../labels";

const NEEDED = ["group", "component", "units", "area_text"] as const;
const EXAMPLES = [
  "B positive, 3 units packed red cells, near Kukatpally",
  "O negative, 2 units PRBC, near Gachibowli",
  "A positive platelets, 4 units, near Secunderabad",
];

type Problem = { title: string; detail?: string } | null;

/** Plain words for what went wrong, and what to do next (critique F31). */
function micProblem(err: unknown): Problem {
  const name = (err as DOMException)?.name;
  if (name === "NotAllowedError" || name === "SecurityError")
    return { title: "The microphone is blocked.", detail: "Allow it in your browser's site settings, or type the request instead." };
  if (name === "NotFoundError") return { title: "No microphone was found.", detail: "Type the request instead." };
  return { title: "The microphone could not start.", detail: "Type the request instead." };
}
function readProblem(err: unknown): Problem {
  return { title: "LifeCall could not read that.", detail: `Try again, or say it another way. (${(err as Error).message})` };
}

export function RequestPanel({ onConfirmed, onPreview }: {
  onConfirmed: (requestId: string) => void;
  onPreview: (point: { lat: number; lng: number } | null) => void;
}) {
  const [text, setText] = useState("");
  const [intake, setIntake] = useState<Intake | null>(null);
  const [area, setArea] = useState("");
  const [busy, setBusy] = useState<"" | "parsing" | "locating" | "confirming">("");
  const [recording, setRecording] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);
  const [language, setLanguage] = useState<Lang>("te");
  const recorder = useRef<MediaRecorder | null>(null);

  useEffect(() => {
    onPreview(intake?.lat != null && intake.lng != null ? { lat: intake.lat, lng: intake.lng } : null);
  }, [intake?.lat, intake?.lng, onPreview]);

  const read = async (promise: Promise<Intake>) => {
    setBusy("parsing");
    setProblem(null);
    try {
      const next = await promise;
      setIntake(next);
      requestAnimationFrame(() => document.querySelector(".parsed")?.scrollIntoView({ behavior: "smooth", block: "start" }));
      setArea(next.place_name || next.area_text || "");
    } catch (err) {
      setProblem(readProblem(err));
    } finally {
      setBusy("");
    }
  };

  const record = async () => {
    if (recording) {
      recorder.current?.stop();
      return;
    }
    setProblem(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream, { mimeType: "audio/webm" });
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        void read(api.parseAudio(new Blob(chunks, { type: "audio/webm" })));
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
    } catch (err) {
      setProblem(micProblem(err));
    }
  };

  const edit = (patch: Partial<Intake>) => {
    if (!intake) return;
    const next = { ...intake, ...patch };
    const missing = new Set<string>(NEEDED.filter((f) => !next[f]));
    if (next.lat == null) missing.add("area_text");
    next.missing = [...missing];
    setIntake(next);
  };

  // A corrected area is found the same way as the first time: Gemini reads the whole need again.
  const relocate = async () => {
    if (!intake || !area.trim()) return;
    setBusy("locating");
    setProblem(null);
    try {
      const sentence = `${label(GROUPS, intake.group)}, ${intake.units ?? ""} units ${label(COMPONENTS, intake.component)}, near ${area.trim()}`;
      const found = await api.parseText(sentence);
      edit({ area_text: found.area_text ?? area.trim(), place_name: found.place_name, lat: found.lat, lng: found.lng });
      if (found.lat == null) setProblem({ title: `“${area.trim()}” was not found near Hyderabad.`, detail: "Try a nearby locality or landmark." });
    } catch (err) {
      setProblem(readProblem(err));
    } finally {
      setBusy("");
    }
  };

  const ready = !!intake && intake.missing.length === 0 && intake.lat != null;
  const confirm = async () => {
    if (!intake || !ready) return;
    setBusy("confirming");
    try {
      const body: Confirmed = {
        group: intake.group!, component: intake.component!, units: intake.units!, area_text: intake.area_text!,
        lat: intake.lat!, lng: intake.lng!, urgency: intake.urgency, language, transcript: intake.transcript,
      };
      onConfirmed((await api.create(body)).request_id);
    } catch (err) {
      setProblem({ title: "The calls could not start.", detail: `Try Confirm again. (${(err as Error).message})` });
    } finally {
      setBusy("");
    }
  };

  const place = intake?.place_name || intake?.area_text;
  return (
    <section className="panel glass" aria-labelledby="ask-title">
      <h1 id="ask-title" className="ask-title">What did the doctor ask for?</h1>
      <p className="ask-sub">Say it or type it, in Telugu, Hindi or English: blood group, what kind, how many units, and where you are.</p>

      {!intake && (
        <>
          <button className={`mic-big ${recording ? "on" : ""}`} onClick={record} disabled={busy !== ""}>
            {recording ? <Square size={22} aria-hidden /> : busy === "parsing" ? <Loader2 className="spin" size={22} aria-hidden /> : <Mic size={24} aria-hidden />}
            {recording ? "Tap when you have finished" : busy === "parsing" ? "Reading your request…" : "Tap and speak"}
          </button>
          <p className="or">or type it</p>
        </>
      )}
      {recording && <p className="rec-note" role="status">Listening… say the blood group, units and area.</p>}

      <div className="field-row" style={intake ? { marginTop: 16 } : undefined}>
        {intake && (
          <button className={`btn ${recording ? "btn-primary" : "btn-quiet"} send`} onClick={record} disabled={busy !== ""}
                  aria-label={recording ? "Stop recording" : "Say it again"}>
            {recording ? <Square size={18} aria-hidden /> : <Mic size={18} aria-hidden />}
          </button>
        )}
        <textarea className="field" rows={2} value={text} disabled={recording} aria-label="Type the request"
                  placeholder="For example: B positive, 3 units, near Kukatpally"
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (text.trim() && busy === "") void read(api.parseText(text));
                    }
                  }} />
        <button className="btn btn-quiet send" onClick={() => void read(api.parseText(text))}
                disabled={!text.trim() || busy !== ""} aria-label="Read what I typed">
          <Send size={18} aria-hidden />
        </button>
      </div>

      {!intake && (
        <div className="examples">
          <p>Or start from an example:</p>
          <ul>
            {EXAMPLES.map((x) => (
              <li key={x}><button disabled={busy !== "" || recording} onClick={() => { setText(x); void read(api.parseText(x)); }}>{x}</button></li>
            ))}
          </ul>
        </div>
      )}

      {problem && <p className="err" role="alert" style={{ marginTop: 14 }}><b>{problem.title}</b>{problem.detail && <small>{problem.detail}</small>}</p>}

      {intake && (
        <div className="parsed">
          {intake.transcript && <p className="heard">Heard: <q>{intake.transcript}</q></p>}
          <div className="chips">
            <label className={`chip ${!intake.group ? "missing" : ""}`}>Blood group
              <select value={intake.group ?? ""} onChange={(e) => edit({ group: e.target.value || null })}>
                <option value="">Choose…</option>
                {GROUPS.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </label>
            <label className={`chip ${!intake.units ? "missing" : ""}`}>Units
              <input type="number" min={1} max={20} inputMode="numeric" value={intake.units ?? ""}
                     onChange={(e) => edit({ units: e.target.value ? Number(e.target.value) : null })} />
            </label>
            <label className={`chip wide ${!intake.component ? "missing" : ""}`}>What kind
              <select value={intake.component ?? ""} onChange={(e) => edit({ component: e.target.value || null })}>
                <option value="">Choose…</option>
                {COMPONENTS.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
              {intake.component && <span className="help">{COMPONENT_HELP[intake.component]}</span>}
            </label>
            <div className={`chip wide ${intake.lat == null ? "missing" : ""}`}>
              <label htmlFor="area">Area</label>
              <div className="area-row">
                <input id="area" value={area} onChange={(e) => setArea(e.target.value)}
                       onKeyDown={(e) => e.key === "Enter" && void relocate()} />
                <button className="btn btn-quiet" onClick={relocate}
                        disabled={busy !== "" || !area.trim() || area.trim() === place}>
                  {busy === "locating" ? <Loader2 className="spin" size={16} aria-hidden /> : <Search size={16} aria-hidden />} Find
                </button>
              </div>
              {intake.lat != null && <span className="help">Shown on the map with the 5 km search area.</span>}
            </div>
            <label className="chip wide">How soon
              <select value={intake.urgency} onChange={(e) => edit({ urgency: e.target.value as "now" | "today" })}>
                <option value="now">Now</option>
                <option value="today">Today</option>
              </select>
            </label>
          </div>

          {ready ? (
            <p className="readback">
              LifeCall will call licensed blood centres near <b>{place}</b> for{" "}
              <b>{intake.units} units of {label(GROUPS, intake.group)} {label(COMPONENTS, intake.component).replace(/^\w/, (c) => c.toLowerCase())}</b>,
              needed {intake.urgency === "now" ? "now" : "today"}.
            </p>
          ) : (
            <p className="missing-note"><TriangleAlert size={16} aria-hidden />
              <span>Still needed: {intake.missing.map((m) => (m === "area_text" ? "area" : m === "component" ? "what kind" : m === "group" ? "blood group" : m)).join(", ")}.
                {intake.lat == null && intake.area_text ? " The area was not found near Hyderabad; correct it and press Find." : ""}</span></p>
          )}

          <details className="more">
            <summary>More options</summary>
            <label>The caller starts in
              <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
                {LANGUAGES.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </label>
            <p>It switches to whatever language the blood bank speaks. You do not need to speak it yourself.</p>
          </details>

          <button className="btn btn-primary btn-block" onClick={confirm} disabled={!ready || busy !== ""}>
            {busy === "confirming" ? <Loader2 className="spin" size={18} aria-hidden /> : <PhoneCall size={18} aria-hidden />}
            Confirm and call
          </button>
        </div>
      )}
      <p className="assure"><Check size={16} aria-hidden /> Nothing is called until you confirm. It usually takes about 2 minutes to hear back.</p>
    </section>
  );
}
