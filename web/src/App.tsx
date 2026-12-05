// One page: the request on the left, the map in the middle, the live calls and the result on
// the right. A request in the URL (?r=...) is reopened from its event stream after a reload.

import { useEffect, useState } from "react";
import { MapPin, Plus } from "lucide-react";
import { api, type Pin } from "./api";
import { AgentSteps, CallTile } from "./components/Activity";
import { LiveMap } from "./components/LiveMap";
import { RequestPanel } from "./components/RequestPanel";
import { Results } from "./components/Results";
import { TopBar } from "./components/TopBar";
import { COMPONENTS, GROUPS, label } from "./labels";
import { useRequest } from "./store";

const RADIUS_KM = 5;

export default function App() {
  const { requestId, snapshot, view, connected, error, open, close } = useRequest();
  const [pins, setPins] = useState<Pin[]>([]);

  useEffect(() => {
    const id = new URLSearchParams(location.search).get("r");
    if (id) void open(id);
  }, [open]);

  const need = snapshot?.request.need;
  useEffect(() => {
    api.facilities(need?.group, need?.component).then((r) => setPins(r.facilities)).catch(() => setPins([]));
  }, [need?.group, need?.component, view.summary]);

  const start = (id: string) => {
    history.replaceState(null, "", `?r=${encodeURIComponent(id)}`);
    void open(id);
  };
  const fresh = () => {
    close();
    useRequest.setState({ requestId: null, snapshot: null, events: [], error: null });
    history.replaceState(null, "", location.pathname);
  };

  const center = snapshot ? { lat: snapshot.request.lat, lng: snapshot.request.lng } : null;
  const calls = view.calls;

  return (
    <div className="app">
      <TopBar view={view} active={!!requestId} />
      <main className="grid">
        <aside className="left">
          {requestId && snapshot ? (
            <section className="panel request current">
              <h2>Request</h2>
              <p className="need">
                <b>{need!.units} units</b> · {label(GROUPS, need!.group)} · {label(COMPONENTS, need!.component)}
              </p>
              <p className="where"><MapPin size={14} /> {snapshot.request.area_text}</p>
              {snapshot.request.transcript && <p className="heard">“{snapshot.request.transcript}”</p>}
              <p className={`conn ${connected ? "on" : ""}`}>{connected ? "Live" : "Reconnecting…"} · {requestId}</p>
              <button className="new" onClick={fresh}><Plus size={15} /> New request</button>
            </section>
          ) : (
            <RequestPanel onConfirmed={start} />
          )}
          {error && <p className="err">{error}</p>}
          <AgentSteps steps={view.steps} />
          {view.notices.map((n, i) => <p key={i} className="notice">{n}</p>)}
        </aside>

        <section className="center">
          <LiveMap center={center} radiusKm={RADIUS_KM} pins={pins} ranked={view.ranked} calls={calls} />
        </section>

        <aside className="right">
          <Results view={view} requestId={requestId} />
          {calls.length > 0 && <h2 className="calls-title">Calls · all at once</h2>}
          {calls.map((c) => <CallTile key={c.callId} call={c} hint={view.hints[c.facilityId]} />)}
          {!requestId && (
            <div className="empty">
              <p>When a request is confirmed, LifeCall finds licensed blood centres within {RADIUS_KM} km, ranks them,
                 and calls several at once. Each answer appears here with the blood bank's own words.</p>
              <p className="fine">Test mode: the blood banks you see answer as simulated blood banks (Gemini voices), never as real ones. No real centre is called.</p>
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}
