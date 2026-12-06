// The request (HLD section 4 steps 1-2). Where to search comes from the device's location when
// the page opens, shown in a card that can be changed; speaking or typing is for the need itself
// (group, kind, units). Gemini reads it, the fields show as chips that can be corrected, the
// console reads it back, and nothing is called until Confirm. A place named in the request takes
// over from the device's location.

import { useEffect, useRef, useState } from "react";
import { Check, Loader2, Mic, PhoneCall, Send, Square, TriangleAlert } from "lucide-react";
import { api, type Confirmed, type Intake, type Lang } from "../api";
import { COMPONENT_HELP, COMPONENTS, GROUPS, LANGUAGES, label } from "../labels";
import { geoState, placeLabel, type Place, type Where } from "../place";
import { WhereCard } from "./Where";

const NEEDED = ["group", "component", "units"] as const;
const NAMES: Record<string, string> = { group: "blood group", component: "what kind", units: "units" };
const EXAMPLES = [
  "B positive, 3 units packed red cells",
  "O negative, 2 units PRBC",
  "A positive platelets, 4 units",
];

// The device's location, found once per visit: a new request reuses it rather than asking again.
let found: { where: Where; device: Place | null } | null = null;

function useDeviceLocation() {
  const [where, setWhere] = useState<Where>(found?.where ?? { state: "asking" });
  const [device, setDevice] = useState<Place | null>(found?.device ?? null);
  useEffect(() => {
    if (found) return;
    let live = true;
    const done = (w: Where, d: Place | null) => {
      found = { where: w, device: d };
      if (!live) return;
      setWhere(w);
      setDevice(d);
    };
    if (!("geolocation" in navigator)) {
      done({ state: "unavailable" }, null);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        // The exact fix never leaves the browser: the API gets it rounded to about 100 m.
        try {
          const at = await api.locatePoint(pos.coords.latitude, pos.coords.longitude);
          if (!at.inside) return done({ state: "outside", km: at.km_from_city }, null);
          const place: Place = { lat: at.lat, lng: at.lng, name: at.place_name, source: "device",
                                 accuracyM: pos.coords.accuracy };
          done({ state: "ready", place }, place);
        } catch {
          done({ state: "unavailable" }, null);
        }
      },
      (err) => done({ state: geoState(err.code) }, null),
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 },
    );
    return () => { live = false; };
  }, []);
  return { where, setWhere, device };
}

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
  const { where, setWhere, device } = useDeviceLocation();
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<"" | "parsing" | "confirming">("");
  const [recording, setRecording] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);
  const [language, setLanguage] = useState<Lang>("te");
  const recorder = useRef<MediaRecorder | null>(null);

  const place = where.state === "ready" ? where.place : null;
  useEffect(() => {
    onPreview(place ? { lat: place.lat, lng: place.lng } : null);
  }, [place?.lat, place?.lng, onPreview]); // eslint-disable-line react-hooks/exhaustive-deps

  const choose = (next: Place) => {
    setWhere({ state: "ready", place: next });
    setNote(null);
  };

  const read = async (promise: Promise<Intake>) => {
    setBusy("parsing");
    setProblem(null);
    setNote(null);
    try {
      const next = await promise;
      setIntake({ ...next, missing: NEEDED.filter((f) => !next[f]) });
      requestAnimationFrame(() => document.querySelector(".parsed")?.scrollIntoView({ behavior: "smooth", block: "start" }));
      // A place named in the request wins: the blood is needed there, not where this phone is.
      if (next.lat != null && next.lng != null) {
        choose({ lat: next.lat, lng: next.lng, name: next.place_name || next.area_text, source: "spoken" });
      } else if (next.area_text) {
        setNote(`“${next.area_text}” from your request was not found near Hyderabad. Edit the area if this is not right.`);
      }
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
    next.missing = NEEDED.filter((f) => !next[f]);
    setIntake(next);
  };

  const ready = !!intake && intake.missing.length === 0 && !!place;
  const confirm = async () => {
    if (!intake || !place || !ready) return;
    setBusy("confirming");
    try {
      const body: Confirmed = {
        group: intake.group!, component: intake.component!, units: intake.units!, area_text: placeLabel(place),
        lat: place.lat, lng: place.lng, urgency: intake.urgency, language, transcript: intake.transcript,
      };
      onConfirmed((await api.create(body)).request_id);
    } catch (err) {
      setProblem({ title: "The calls could not start.", detail: `Try Confirm again. (${(err as Error).message})` });
    } finally {
      setBusy("");
    }
  };

  const stillNeeded = [...(intake?.missing ?? []).map((m) => NAMES[m] ?? m), ...(place ? [] : ["the area"])];
  return (
    <section className="panel glass" aria-labelledby="ask-title">
      <h1 id="ask-title" className="ask-title">What did the doctor ask for?</h1>
      <p className="ask-sub">Say it or type it, in Telugu, Hindi or English: the blood group, what kind and how many units.</p>

      <WhereCard where={where} device={device} note={note} onChange={choose} disabled={busy !== ""} />

      {!intake && (
        <>
          <button className={`mic-big ${recording ? "on" : ""}`} onClick={record} disabled={busy !== ""}>
            {recording ? <Square size={22} aria-hidden /> : busy === "parsing" ? <Loader2 className="spin" size={22} aria-hidden /> : <Mic size={24} aria-hidden />}
            {recording ? "Tap when you have finished" : busy === "parsing" ? "Reading your request…" : "Tap and speak"}
          </button>
          <p className="or">or type it</p>
        </>
      )}
      {recording && <p className="rec-note" role="status">Listening… say the blood group, what kind and how many units.</p>}

      <div className="field-row" style={intake ? { marginTop: 16 } : undefined}>
        {intake && (
          <button className={`btn ${recording ? "btn-primary" : "btn-quiet"} send`} onClick={record} disabled={busy !== ""}
                  aria-label={recording ? "Stop recording" : "Say it again"}>
            {recording ? <Square size={18} aria-hidden /> : <Mic size={18} aria-hidden />}
          </button>
        )}
        <textarea className="field" rows={2} value={text} disabled={recording} aria-label="Type the request"
                  placeholder="For example: B positive, 3 units packed red cells"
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
            <label className="chip wide">How soon
              <select value={intake.urgency} onChange={(e) => edit({ urgency: e.target.value as "now" | "today" })}>
                <option value="now">Now</option>
                <option value="today">Today</option>
              </select>
            </label>
          </div>

          {ready ? (
            <p className="readback">
              LifeCall will call licensed blood centres near <b>{placeLabel(place!)}</b> for{" "}
              <b>{intake.units} units of {label(GROUPS, intake.group)} {label(COMPONENTS, intake.component).replace(/^\w/, (c) => c.toLowerCase())}</b>,
              needed {intake.urgency === "now" ? "now" : "today"}.
            </p>
          ) : (
            <p className="missing-note"><TriangleAlert size={16} aria-hidden />
              <span>Still needed: {stillNeeded.join(", ")}.
                {!place && where.state === "asking" ? " Your location is still being found." : ""}</span></p>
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
