// The pop-up that asks how this visitor's calls are answered (builder's decision, 6 Dec):
// simulated blood banks, the visitor's own phone, or real blood banks. No PIN; the server caps
// the two test modes site-wide and says so if today's are used up.
// A native modal dialog like Safeguards, but with no way out except a choice (builder, 6 Dec):
// no close button, and Escape does nothing. Simulated is preselected, so one tap continues.

import { useEffect, useRef, useState } from "react";
import { Bot, Building2, Smartphone } from "lucide-react";
import { useCallMode, type CallMode } from "../callMode";

const OPTIONS: { mode: CallMode; icon: typeof Bot; title: string; text: string }[] = [
  { mode: "demo", icon: Bot, title: "Simulated blood banks",
    text: "Gemini voices answer as blood banks. Nobody real is phoned." },
  { mode: "my_phone", icon: Smartphone, title: "Ring my phone",
    text: "Your mobile rings as the top blood bank: answer it and play the staff, in Telugu, Hindi or English. The rest are simulated." },
  { mode: "real", icon: Building2, title: "Real blood banks",
    text: "Up to 3 licensed blood banks near the search point are phoned live. LifeCall says it is an AI with an enquiry, never that a patient is waiting, and never asks them to keep blood aside." },
];

export function CallModeDialog() {
  const s = useCallMode();
  const dialog = useRef<HTMLDialogElement>(null);
  const [pick, setPick] = useState<CallMode>(s.mode);
  const [phone, setPhone] = useState(s.phone);
  const [error, setError] = useState("");

  useEffect(() => {
    const d = dialog.current;
    if (d && !d.open) d.showModal();
  }, []);

  const go = () => {
    setError("");
    if (pick === "my_phone" && phone.replace(/\D/g, "").length < 10) return setError("Give your 10-digit mobile number.");
    s.choose(pick, phone.trim());
  };

  return (
    <dialog ref={dialog} className="sg cm" aria-labelledby="cm-title" onCancel={(e) => e.preventDefault()}
            // A browser may still close it on a repeated Escape: open it again until a choice is made.
            onClose={() => { if (useCallMode.getState().open) dialog.current?.showModal(); }}>
      <form className="sg-in" method="dialog" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <header>
          <h1 id="cm-title">Who answers LifeCall’s calls?</h1>
        </header>
        <fieldset className="cm-options">
          <legend className="sr-only">Who answers the calls</legend>
          {OPTIONS.map(({ mode, icon: Icon, title, text }) => (
            <label key={mode} className={`cm-opt ${pick === mode ? "on" : ""}`}>
              <input type="radio" name="cm" value={mode} checked={pick === mode} onChange={() => setPick(mode)} />
              <Icon size={20} aria-hidden />
              <span><b>{title}</b><span>{text}</span></span>
            </label>
          ))}
        </fieldset>
        {pick === "my_phone" && (
          <div className="cm-fields">
            <label>Your mobile number
              <input type="tel" inputMode="tel" autoComplete="tel" placeholder="98xxxxxxxx" value={phone} autoFocus
                     onChange={(e) => setPhone(e.target.value)} required maxLength={16} />
            </label>
          </div>
        )}
        {error && <p className="err" role="alert"><b>{error}</b></p>}
        <button className="btn btn-primary">
          {pick === "demo" ? "Continue with simulated blood banks" : pick === "my_phone" ? "Ring my phone" : "Call real blood banks"}
        </button>
        {pick === "my_phone" && <p className="sg-lead">Your number is used only for this request’s call; the log keeps it masked.</p>}
      </form>
    </dialog>
  );
}
