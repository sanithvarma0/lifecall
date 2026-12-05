// The request (HLD section 4 steps 1-2): speak or type it, Gemini parses it, the fields show as
// chips that can be corrected, the console reads it back, and nothing is called until Confirm.

import { useRef, useState } from "react";
import { Check, Loader2, Mic, PhoneCall, Send, Square, TriangleAlert } from "lucide-react";
import { api, type Confirmed, type Intake, type Lang } from "../api";
import { COMPONENTS, GROUPS, LANGUAGES, label } from "../labels";

const NEEDED = ["group", "component", "units", "area_text"] as const;

export function RequestPanel({ onConfirmed }: { onConfirmed: (requestId: string) => void }) {
  const [text, setText] = useState("");
  const [intake, setIntake] = useState<Intake | null>(null);
  const [busy, setBusy] = useState<"" | "parsing" | "confirming">("");
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState("");
  const [language, setLanguage] = useState<Lang>("te");
  const recorder = useRef<MediaRecorder | null>(null);

  const parsed = async (promise: Promise<Intake>) => {
    setBusy("parsing");
    setError("");
    try {
      setIntake(await promise);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  };

  const record = async () => {
    if (recording) {
      recorder.current?.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream, { mimeType: "audio/webm" });
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        void parsed(api.parseAudio(new Blob(chunks, { type: "audio/webm" })));
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
    } catch (err) {
      setError(`Microphone: ${(err as Error).message}`);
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

  const ready = intake && intake.missing.length === 0 && intake.lat != null;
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
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="panel request">
      <h2>Request</h2>
      <p className="hint">Say or type the need, in Telugu, Hindi or English: group, component, units, and where.</p>
      <div className="ask">
        <button className={`mic ${recording ? "on" : ""}`} onClick={record} disabled={busy !== ""}
                aria-label={recording ? "Stop recording" : "Record the request"}>
          {recording ? <Square size={18} /> : <Mic size={18} />}
        </button>
        <input value={text} onChange={(e) => setText(e.target.value)} disabled={recording}
               placeholder="O negative, 2 units PRBC, near Gachibowli"
               onKeyDown={(e) => e.key === "Enter" && text.trim() && void parsed(api.parseText(text))} />
        <button className="send" onClick={() => void parsed(api.parseText(text))} disabled={!text.trim() || busy !== ""}
                aria-label="Read the request">
          {busy === "parsing" ? <Loader2 className="spin" size={18} /> : <Send size={18} />}
        </button>
      </div>
      {recording && <p className="rec">● Recording… tap the square when done</p>}

      {intake && (
        <div className="parsed">
          {intake.transcript && <p className="heard">Heard: “{intake.transcript}”</p>}
          <div className="chips">
            <Chip missing={!intake.group} title="Blood group">
              <select value={intake.group ?? ""} onChange={(e) => edit({ group: e.target.value || null })}>
                <option value="">Blood group?</option>
                {GROUPS.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </Chip>
            <Chip missing={!intake.component} title="Component">
              <select value={intake.component ?? ""} onChange={(e) => edit({ component: e.target.value || null })}>
                <option value="">Component?</option>
                {COMPONENTS.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </Chip>
            <Chip missing={!intake.units} title="Units">
              <input type="number" min={1} max={20} value={intake.units ?? ""} placeholder="Units?"
                     onChange={(e) => edit({ units: e.target.value ? Number(e.target.value) : null })} />
              <span>units</span>
            </Chip>
            <Chip missing={intake.lat == null} title="Area">
              <span>{intake.place_name || intake.area_text || "Area?"}</span>
            </Chip>
            <Chip title="Urgency">
              <select value={intake.urgency} onChange={(e) => edit({ urgency: e.target.value as "now" | "today" })}>
                <option value="now">Now</option>
                <option value="today">Today</option>
              </select>
            </Chip>
          </div>

          {ready ? (
            <p className="readback">
              Calling licensed blood centres near <b>{intake.place_name || intake.area_text}</b> for{" "}
              <b>{intake.units} units of {label(GROUPS, intake.group)} {label(COMPONENTS, intake.component).toLowerCase()}</b>,
              needed {intake.urgency === "now" ? "now" : "today"}.
            </p>
          ) : (
            <p className="missing"><TriangleAlert size={15} /> Still needed: {intake.missing.map((m) => m.replace("_text", "")).join(", ")}.
              {intake.lat == null && intake.area_text ? " The area was not found near Hyderabad." : ""}</p>
          )}

          <div className="confirm-row">
            <label>Calls start in{" "}
              <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
                {LANGUAGES.map(([c, l]) => <option key={c} value={c}>{l}</option>)}
              </select>
            </label>
            <button className="confirm" onClick={confirm} disabled={!ready || busy !== ""}>
              {busy === "confirming" ? <Loader2 className="spin" size={16} /> : <PhoneCall size={16} />}
              Confirm and call
            </button>
          </div>
        </div>
      )}
      {error && <p className="err">{error}</p>}
      <p className="fine"><Check size={13} /> Nothing is called until you confirm.</p>
    </section>
  );
}

function Chip({ children, missing, title }: { children: React.ReactNode; missing?: boolean; title: string }) {
  return <div className={`chip ${missing ? "missing" : ""}`} title={title}>{children}</div>;
}
