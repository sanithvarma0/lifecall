// The request (HLD section 4 steps 1-2). Where to search comes from the device's location when
// the page opens, shown in a card that can be changed. The need itself (group, kind, units) is
// told to LifeCall in a live voice conversation (Gemini Live, voiceIntake.ts): it asks for what
// is missing and reads the request back, while the chips fill in. Typing still works (Gemini
// reads the text). The chips can be corrected, and nothing is called until Confirm. A place
// named in the request takes over from the device's location.

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Loader2, Mic, PhoneCall, Send, Square, TriangleAlert } from "lucide-react";
import { heardText, useVoiceIntake, type IntakeUpdate, type TalkLine, type TalkStatus, type AgentState } from "../voiceIntake";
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
  const [problem, setProblem] = useState<Problem>(null);
  const [language, setLanguage] = useState<Lang>("te");
  const lastArea = useRef<string | null>(null);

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

  // A place the person names in the conversation is found the way a typed one is.
  const spokenArea = async (area: string) => {
    try {
      const found = await api.locateArea(area);
      choose({ lat: found.lat, lng: found.lng, name: found.place_name ?? area, source: "spoken" });
    } catch {
      setNote(`“${area}” from the conversation was not found near Hyderabad. Edit the area if this is not right.`);
    }
  };

  // Each change the agent saves fills the chips; a value it has not heard leaves the chip as it is.
  const onVoice = (u: IntakeUpdate) => {
    setIntake((prev) => {
      const base: Intake = prev ?? { group: null, component: null, units: null, area_text: null, urgency: "now",
                                     language: "en", transcript: "", missing: [...NEEDED], lat: null, lng: null,
                                     place_name: null };
      const next = { ...base, group: u.group ?? base.group, component: u.component ?? base.component,
                     units: u.units ?? base.units, urgency: u.urgency ?? base.urgency };
      return { ...next, missing: NEEDED.filter((f) => !next[f]) };
    });
    if (u.area && u.area !== lastArea.current) {
      lastArea.current = u.area;
      void spokenArea(u.area);
    }
  };
  const talk = useVoiceIntake(onVoice);
  const talking = talk.status === "connecting" || talk.status === "live";
  const startTalk = () => {
    setProblem(null);
    lastArea.current = null;
    void talk.start(place ? placeLabel(place) : null);
  };

  const edit = (patch: Partial<Intake>) => {
    if (!intake) return;
    const next = { ...intake, ...patch };
    next.missing = NEEDED.filter((f) => !next[f]);
    setIntake(next);
  };

  const ready = !!intake && intake.missing.length === 0 && !!place;
  const heard = talk.lines.length ? heardText(talk.lines) : intake?.transcript ?? "";
  // Once the conversation completes the request, LifeCall asks them to tap Confirm: the button sits
  // in the conversation, under what LifeCall just said, rather than below the fold.
  const confirmInTalk = ready && talk.lines.length > 0;
  useEffect(() => {
    if (confirmInTalk) document.querySelector(".confirm-btn")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [confirmInTalk]);
  const confirm = async () => {
    if (!intake || !place || !ready) return;
    setBusy("confirming");
    try {
      const body: Confirmed = {
        group: intake.group!, component: intake.component!, units: intake.units!, area_text: placeLabel(place),
        lat: place.lat, lng: place.lng, urgency: intake.urgency, language, transcript: heard,
      };
      onConfirmed((await api.create(body)).request_id);
    } catch (err) {
      setProblem({ title: "The calls could not start.", detail: `Try Confirm again. (${(err as Error).message})` });
    } finally {
      setBusy("");
    }
  };

  const confirmButton = () => (
    <button className="btn btn-primary btn-block confirm-btn" onClick={confirm} disabled={!ready || busy !== ""}>
      {busy === "confirming" ? <Loader2 className="spin" size={18} aria-hidden /> : <PhoneCall size={18} aria-hidden />}
      Confirm and call
    </button>
  );
  const stillNeeded = [...(intake?.missing ?? []).map((m) => NAMES[m] ?? m), ...(place ? [] : ["the area"])];
  return (
    <section className="panel glass" aria-labelledby="ask-title">
      <h1 id="ask-title" className="ask-title">What did the doctor ask for?</h1>
      <p className="ask-sub">Talk to LifeCall or type it, in Telugu, Hindi or English: the blood group, what kind and how many units.</p>

      <WhereCard where={where} device={device} note={note} onChange={choose} disabled={busy !== ""} />

      {!intake && !talking && (
        <>
          <button className="mic-big" onClick={startTalk} disabled={busy !== ""}>
            {busy === "parsing" ? <Loader2 className="spin" size={22} aria-hidden /> : <Mic size={24} aria-hidden />}
            {busy === "parsing" ? "Reading your request…" : "Talk to LifeCall"}
          </button>
          <p className="or">or type it</p>
        </>
      )}
      {(talking || talk.lines.length > 0) && (
        <Conversation status={talk.status} lines={talk.lines} agentState={talk.agentState} onStop={() => void talk.stop()}
                      action={confirmInTalk ? confirmButton() : null} />
      )}
      {talk.problem && <p className="err" role="alert" style={{ marginTop: 14 }}><b>{talk.problem}</b></p>}

      <div className="field-row" style={intake || talking ? { marginTop: 16 } : undefined}>
        {intake && !talking && (
          <button className="btn btn-quiet send" onClick={startTalk} disabled={busy !== ""} aria-label="Talk to LifeCall again">
            <Mic size={18} aria-hidden />
          </button>
        )}
        <textarea className="field" rows={2} value={text} aria-label="Type the request"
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

      {!intake && !talking && (
        <div className="examples">
          <p>Or start from an example:</p>
          <ul>
            {EXAMPLES.map((x) => (
              <li key={x}><button disabled={busy !== ""} onClick={() => { setText(x); void read(api.parseText(x)); }}>{x}</button></li>
            ))}
          </ul>
        </div>
      )}

      {problem && <p className="err" role="alert" style={{ marginTop: 14 }}><b>{problem.title}</b>{problem.detail && <small>{problem.detail}</small>}</p>}

      {intake && (
        <div className="parsed">
          {heard && <p className="heard">Heard: <q>{heard}</q></p>}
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

          {!confirmInTalk && confirmButton()}
        </div>
      )}
      <p className="assure"><Check size={16} aria-hidden /> Nothing is called until you confirm. It usually takes about 2 minutes to hear back.</p>
    </section>
  );
}

const TALK_STATE: Record<string, string> = {
  speaking: "LifeCall is speaking",
  thinking: "LifeCall is thinking…",
  listening: "Listening… speak any time",
};

/** The live conversation: who is speaking, the last few lines, and a way to end it. */
function Conversation({ status, lines, agentState, onStop, action }: {
  status: TalkStatus; lines: TalkLine[]; agentState: AgentState; onStop: () => void; action: ReactNode;
}) {
  const live = status === "live";
  const state = status === "connecting" ? "Connecting to LifeCall…"
    : live ? TALK_STATE[agentState] ?? "Listening… speak any time" : "Conversation ended";
  return (
    <div className={`talk ${live ? "live" : ""} ${live && agentState === "speaking" ? "speaking" : ""}`}>
      <div className="talk-head">
        <span className="talk-state" role="status">
          {status === "connecting" ? <Loader2 className="spin" size={16} aria-hidden /> : <span className="dot" aria-hidden />}
          {state}
        </span>
        {(live || status === "connecting") && (
          <button className="btn btn-quiet talk-stop" onClick={onStop}><Square size={14} aria-hidden /> End</button>
        )}
      </div>
      {lines.length > 0 && (
        <ol className="talk-lines" aria-live="polite">
          {lines.slice(-6).map((l) => (
            <li key={l.id} className={l.who}><span className="who">{l.who === "agent" ? "LifeCall" : "You"}</span>
              <span className="said">{l.text}</span></li>
          ))}
        </ol>
      )}
      {action}
    </div>
  );
}
