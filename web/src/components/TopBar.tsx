// The top bar: the name, the test-mode strip (always on screen and not a control: critique F2,
// F33), and the way into the Safeguards screen. The builder's PIN switch lives inside Safeguards.

import { useEffect, useRef, useState } from "react";
import { Droplet, FlaskConical, PhoneCall, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api";
import { MODE_STRIP, useCallMode } from "../callMode";
import { CallModeDialog } from "./CallModeDialog";
import { Safeguards } from "./Safeguards";

export type Mode = { test_mode: boolean; switch_locked: boolean };

export function TopBar() {
  const [mode, setMode] = useState<Mode | null>(null);
  const [showRules, setShowRules] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    api.mode().then(setMode).catch(() => setMode(null));
  }, []);

  const off = mode?.test_mode === false;
  const calls = useCallMode();
  const strip = MODE_STRIP[calls.mode];
  return (
    <header className="topbar glass">
      <div className="brand">
        <Droplet size={20} fill="currentColor" aria-hidden />
        <span>LifeCall</span>
        <span className="by">calls by Gemini Live</span>
      </div>
      <p className={`testmode ${off ? "off" : calls.mode !== "demo" ? "judge" : ""}`} role="status">
        {off ? <ShieldAlert size={16} aria-hidden /> : <FlaskConical size={16} aria-hidden />}
        {off ? "Test mode off: every call is refused"
          : <span>{strip.short}<span className="wide-only">{strip.long}</span></span>}
      </p>
      <button className="btn-link" onClick={() => calls.show()}>
        <PhoneCall size={16} aria-hidden /> <span className="wide-only">Who answers</span><span className="narrow-only">Calls</span>
      </button>
      {calls.open && <CallModeDialog />}
      <button ref={opener} className="btn-link" onClick={() => setShowRules(true)}>
        <ShieldCheck size={16} aria-hidden /> Safeguards
      </button>
      {showRules && (
        <Safeguards mode={mode} onMode={setMode}
                    onClose={() => { setShowRules(false); opener.current?.focus(); }} />
      )}
    </header>
  );
}
