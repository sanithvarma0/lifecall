// How this visitor's calls are answered (backend/judge.py): simulated blood banks, their own phone
// ringing as the top blood bank, or real blood banks phoned with an AI's enquiry. No PIN (builder's
// decision, 6 Dec: only judges get the link); the server caps both test modes site-wide. Kept for
// this browser tab only (sessionStorage), never sent anywhere but the request it starts.

import { create } from "zustand";

export type CallMode = "demo" | "my_phone" | "real";

interface CallModeState {
  mode: CallMode;
  phone: string;
  chosen: boolean;   // the pop-up was answered in this tab
  open: boolean;     // the pop-up is showing
  choose: (mode: CallMode, phone?: string) => void;
  show: () => void;
}

const KEY = "lifecall.callMode";

function saved(): Pick<CallModeState, "mode" | "phone" | "chosen"> {
  try {
    const raw = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
    if (raw && ["demo", "my_phone", "real"].includes(raw.mode)) return { ...raw, chosen: true };
  } catch { /* nothing saved */ }
  return { mode: "demo", phone: "", chosen: false };
}

export const useCallMode = create<CallModeState>((set) => {
  const start = saved();
  return {
    ...start,
    open: !start.chosen,
    choose: (mode, phone = "") => {
      const next = { mode, phone: mode === "my_phone" ? phone : "" };
      try { sessionStorage.setItem(KEY, JSON.stringify(next)); } catch { /* private mode */ }
      set({ ...next, chosen: true, open: false });
    },
    show: () => set({ open: true }),
  };
});

/** The words for the top bar's strip. */
export const MODE_STRIP: Record<CallMode, { short: string; long: string }> = {
  demo: { short: "Test mode · simulated blood banks", long: ", no real centre is called" },
  my_phone: { short: "Judge test · your phone rings", long: " as the top blood bank; the rest are simulated" },
  real: { short: "Judge test · real blood banks", long: ": up to 3 called live with an AI's enquiry" },
};

/** The body fields a request carries for its call mode. */
export function modeFields(s: Pick<CallModeState, "mode" | "phone">) {
  return { call_mode: s.mode, ...(s.mode === "my_phone" ? { judge_phone: s.phone } : {}) };
}
