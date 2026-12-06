// One screen: the night map of the city as the ground; the request and where it stands on the left
// glass rail; the answers as a bento on the right. On a phone the same pieces stack in one column
// under a short map strip. A request in the URL (?r=...) is reopened from its event stream after a
// reload.

import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { MapPin, Maximize2, Minimize2, Plus, ShieldCheck } from "lucide-react";
import { api, type Pin } from "./api";
import { AgentSteps } from "./components/Activity";
import { LiveMap, type Pad } from "./components/LiveMap";
import { RequestPanel } from "./components/RequestPanel";
import { Answers } from "./components/Results";
import { TopBar } from "./components/TopBar";
import { COMPONENTS, GROUPS, label, mmss } from "./labels";
import { useRequest } from "./store";
import { LIVE, centres, holdDone, statusLine, type View } from "./view";

const RADIUS_KM = 5;
const WIDE = "(min-width: 1024px)";

/** Map padding so the search area sits in the part of the map the glass rails leave visible. */
function usePad(): Pad {
  const measure = (): Pad => {
    if (!window.matchMedia(WIDE).matches) return { l: 16, r: 16, t: 16, b: 40 };
    const left = document.querySelector(".rail-left")?.getBoundingClientRect();
    const right = document.querySelector(".rail-right")?.getBoundingClientRect();
    return { l: (left?.right ?? 0) + 16, r: right ? window.innerWidth - right.left + 16 : 16, t: 90, b: 56 };
  };
  const [pad, setPad] = useState<Pad>({ l: 16, r: 16, t: 16, b: 40 });
  useLayoutEffect(() => {
    const update = () => setPad(measure());
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, []);
  return pad;
}

export default function App() {
  const { requestId, snapshot, view, connected, error, open, close } = useRequest();
  const [pins, setPins] = useState<Pin[]>([]);
  const [preview, setPreview] = useState<{ lat: number; lng: number } | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [tall, setTall] = useState(false);
  const pad = usePad();

  useEffect(() => {
    const id = new URLSearchParams(location.search).get("r");
    if (id) void open(id);
  }, [open]);

  const need = snapshot?.request.need;
  useEffect(() => {
    api.facilities(need?.group, need?.component).then((r) => setPins(r.facilities)).catch(() => setPins([]));
  }, [need?.group, need?.component, view.summary]);

  // The tab title follows the request, so a family member who looked away sees the answer land (F24).
  useEffect(() => {
    const yes = centres(view).some((c) => c.outcome === "available");
    const live = view.calls.some((c) => c.outcome == null && LIVE.has(c.status));
    document.title = !requestId ? "LifeCall · find blood, verified"
      : view.hold?.status === "held" ? "Kept aside · LifeCall"
      : yes ? "Answer ready · LifeCall"
      : live ? "Calling… · LifeCall" : "LifeCall";
  }, [requestId, view]);

  const start = (id: string) => {
    history.replaceState(null, "", `?r=${encodeURIComponent(id)}`);
    setPreview(null);
    void open(id);
  };
  const fresh = () => {
    close();
    useRequest.setState({ requestId: null, snapshot: null, events: [], error: null });
    history.replaceState(null, "", location.pathname);
    setFocus(null);
  };
  const select = useCallback((id: string) => {
    setFocus(id);
    const tile = document.getElementById(`centre-${id}`);
    tile?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    tile?.focus({ preventScroll: true });
  }, []);
  const onPreview = useCallback((p: { lat: number; lng: number } | null) => setPreview(p), []);

  const center = snapshot ? { lat: snapshot.request.lat, lng: snapshot.request.lng } : preview;

  return (
    <div className="app">
      <TopBar />
      <div className={`backdrop ${tall ? "tall" : ""}`}>
        <LiveMap center={center} radiusKm={RADIUS_KM} pins={pins} ranked={view.ranked} calls={view.calls}
                 focus={focus} onSelect={select} pad={pad} />
        <button className="btn btn-quiet map-toggle" onClick={() => setTall((t) => !t)}>
          {tall ? <Minimize2 size={16} aria-hidden /> : <Maximize2 size={16} aria-hidden />}
          {tall ? "Smaller map" : "Bigger map"}
        </button>
      </div>

      {/* On a phone, once the answer is final, "Go here" comes first (the rails stack in one column). */}
      <main className={`stage ${requestId && holdDone(view) ? "done" : ""}`}>
        <aside className="rail rail-left" aria-label="Your request">
          {requestId ? (
            snapshot ? <CurrentRequest view={view} snapshot={snapshot} connected={connected} onNew={fresh} />
              : !error && <section className="panel glass"><p className="status-sub">Opening your request…</p></section>
          ) : (
            <RequestPanel onConfirmed={start} onPreview={onPreview} />
          )}
          {error && (
            <p className="err glass" role="alert"><b>This request could not be opened.</b>
              <small>It may have expired. Start a new one. ({error})</small>
              <button className="btn btn-quiet" onClick={fresh}><Plus size={16} aria-hidden /> New request</button></p>
          )}
          {requestId && <AgentSteps steps={view.steps} notices={view.notices} requestId={requestId} />}
        </aside>

        <section className="rail rail-right" aria-label="Answers">
          {requestId && snapshot ? (
            <Answers view={view} requestId={requestId} need={need} pins={pins} focus={focus} onFocus={setFocus} onNew={fresh} />
          ) : !requestId && <Example />}
        </section>
      </main>
    </div>
  );
}

function CurrentRequest({ view, snapshot, connected, onNew }: {
  view: View;
  snapshot: NonNullable<ReturnType<typeof useRequest.getState>["snapshot"]>;
  connected: boolean;
  onNew: () => void;
}) {
  const [now, setNow] = useState(Date.now());
  const [leaving, setLeaving] = useState(false);
  const r = snapshot.request;
  const status = statusLine(view, r.area_text);
  const live = status.tone === "calling";
  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [live]);
  const elapsed = view.startedAt && live ? mmss(now - Date.parse(view.startedAt)) : null;
  const first = view.startedAt && view.firstConfirmedAt ? mmss(Date.parse(view.firstConfirmedAt) - Date.parse(view.startedAt)) : null;

  return (
    <section className="panel glass current" aria-labelledby="need-title">
      <h1 id="need-title" className="need-line">
        {r.need.units} units · {label(GROUPS, r.need.group)} · {label(COMPONENTS, r.need.component)}
      </h1>
      <p className="where"><MapPin size={16} aria-hidden /> Near {r.area_text}</p>
      {r.transcript && <p className="heard">You said: <q>{r.transcript}</q></p>}

      <div className={`status-line ${status.tone}`} role="status" aria-live="polite">
        <span className="dot" aria-hidden />
        <span>{status.text}</span>
        {elapsed && <span className="timer num">{elapsed}</span>}
      </div>
      {first && <p className="status-sub">First confirmed answer after <span className="num">{first}</span>.</p>}
      {!connected && <p className="conn-lost">Reconnecting to the live updates…</p>}

      {!leaving ? (
        <div className="new-req">
          <button className="btn btn-quiet" onClick={() => (live ? setLeaving(true) : onNew())}>
            <Plus size={16} aria-hidden /> New request
          </button>
        </div>
      ) : (
        <div className="leave" role="alert">
          <p>Calls are still running. They finish on their own within a few minutes; this page is your only view of the
            answers. Keep this link to come back: the address bar holds it.</p>
          <div className="row">
            <button className="btn btn-quiet" onClick={() => setLeaving(false)}>Stay here</button>
            <button className="btn btn-quiet" onClick={onNew}>Start a new request</button>
          </div>
        </div>
      )}
    </section>
  );
}

/** Before a request: what an answer will look like, so the proof is visible from the first screen. */
function Example() {
  return (
    <section className="example glass" aria-labelledby="example-title">
      <h2 id="example-title">What you will see</h2>
      <ol className="how">
        <li><span><b>LifeCall phones several licensed blood centres at once</b>, in Telugu, Hindi or English.</span></li>
        <li><span><b>Each answer shows the blood bank’s own words</b>, checked against the call before it is shown.</span></li>
        <li><span><b>You choose a centre</b>; LifeCall asks them to keep the units aside and gives you the address and what to bring.</span></li>
      </ol>
      <article className="tile ok" aria-label="Example answer">
        <header className="tile-head">
          <span className="rank ok sim" aria-hidden>1</span>
          <h3>Aayush Blood Centre</h3>
          <span className="pill ok"><span className="dot" aria-hidden />Available</span>
        </header>
        <div className="tile-meta"><span className="tag-sim">Simulated example</span></div>
        <p className="headline">30 units in stock</p>
        <figure className="quote">
          <q lang="te">కరెంట్ గా 30 యూనిట్స్ ఉన్నాయి</q>
          <figcaption><ShieldCheck size={14} aria-hidden /> Their words, checked against the call transcript</figcaption>
        </figure>
      </article>
    </section>
  );
}
