// The top bar: brand, the test-mode banner (always visible; HLD section 8), the PIN-locked
// switch, and the live KPIs (SCOPE: calls live, confirmed, time to first confirmation).

import { useEffect, useState } from "react";
import { Droplet, FlaskConical, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { mmss } from "../labels";
import { kpis, type View } from "../view";
import { Safeguards } from "./Safeguards";

export function TopBar({ view, active }: { view: View; active: boolean }) {
  const [mode, setMode] = useState<{ test_mode: boolean; switch_locked: boolean } | null>(null);
  const [asking, setAsking] = useState(false);
  const [showRules, setShowRules] = useState(false);
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    api.mode().then(setMode).catch(() => setMode(null));
  }, []);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const k = kpis(view, now);
  const switchMode = async () => {
    if (!mode) return;
    try {
      setMode({ ...mode, ...(await api.setMode(!mode.test_mode, pin)) });
      setAsking(false);
      setPin("");
      setError("");
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <header className="topbar">
      <div className="brand">
        <Droplet size={22} fill="currentColor" />
        <span>LifeCall</span>
        <small>coordinator console</small>
      </div>

      <div className="kpis" aria-live="polite">
        <Kpi label="Calls live" value={active ? String(k.live) : "–"} hot={k.live > 0} />
        <Kpi label="Confirmed" value={active ? String(k.confirmed) : "–"} good={k.confirmed > 0} />
        <Kpi label="First confirmation" value={k.toFirst != null ? mmss(k.toFirst) : k.elapsed != null ? `… ${mmss(k.elapsed)}` : "–"} />
      </div>

      <button className="sg-open" onClick={() => setShowRules(true)}>
        <ShieldCheck size={16} /> Safeguards
      </button>
      <button className={`mode ${mode?.test_mode === false ? "live" : ""}`} onClick={() => setAsking((a) => !a)}
              title="Test mode: no real blood bank is called; answers come from simulated blood banks (or the builder's own phone in the builder's tests)">
        {mode?.test_mode === false ? <ShieldAlert size={16} /> : <FlaskConical size={16} />}
        {mode == null ? "Mode unknown" : mode.test_mode ? "TEST MODE ON" : "TEST MODE OFF · nothing is dialled"}
      </button>
      {asking && mode && (
        <div className="mode-pop">
          {mode.switch_locked ? (
            <p>The switch is locked: no TEST_MODE_PIN is set. Real blood banks are never called in this prototype.</p>
          ) : (
            <>
              <p>Enter the PIN to turn test mode {mode.test_mode ? "off" : "on"}. Even with it off, this prototype dials no real facility.</p>
              <input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(e.target.value)} placeholder="PIN" />
              <button onClick={switchMode} disabled={!pin}>Switch</button>
              {error && <p className="err">{error}</p>}
            </>
          )}
        </div>
      )}
      {showRules && <Safeguards onClose={() => setShowRules(false)} />}
    </header>
  );
}

function Kpi({ label, value, hot, good }: { label: string; value: string; hot?: boolean; good?: boolean }) {
  return (
    <div className={`kpi ${hot ? "hot" : ""} ${good ? "good" : ""}`}>
      <b>{value}</b>
      <span>{label}</span>
    </div>
  );
}
