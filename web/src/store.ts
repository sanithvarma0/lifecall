// The request on screen and its live events (ported from AgentHire's store). The event stream
// replays from the start, then follows live; a reconnect resumes after the last seq seen.

import { create } from "zustand";
import { api, type LcEvent, type Snapshot } from "./api";
import { buildView, type View } from "./view";

interface RequestState {
  requestId: string | null;
  snapshot: Snapshot | null;
  events: LcEvent[];
  view: View;
  connected: boolean;
  error: string | null;
  open: (id: string) => Promise<void>;
  close: () => void;
}

let source: EventSource | null = null;
const TYPES = ["request.updated", "agent.step", "agent.summary", "ranking.updated", "call.queued", "call.status",
               "call.refused", "call.retry_scheduled", "call.line", "call.fact", "call.outcome", "map.pin",
               "hold.status", "sms.sent", "mode.changed"];

export const useRequest = create<RequestState>((set, get) => ({
  requestId: null,
  snapshot: null,
  events: [],
  view: buildView([]),
  connected: false,
  error: null,

  open: async (id) => {
    get().close();
    set({ requestId: id, snapshot: null, events: [], view: buildView([]), error: null });
    try {
      set({ snapshot: await api.snapshot(id) });
    } catch (err) {
      set({ error: (err as Error).message });
      return;
    }
    source = new EventSource(`/api/requests/${encodeURIComponent(id)}/events`);
    source.onopen = () => set({ connected: true });
    source.onerror = () => set({ connected: false });
    const onEvent = (msg: MessageEvent) => {
      let event: LcEvent;
      try {
        event = JSON.parse(msg.data) as LcEvent;
      } catch {
        return;
      }
      const seen = get().events;
      if (seen.length && event.seq <= seen[seen.length - 1].seq) return; // a reconnect replays
      const events = [...seen, event];
      set({ events, view: buildView(events) });
    };
    for (const type of TYPES) source.addEventListener(type, onEvent);
  },

  close: () => {
    source?.close();
    source = null;
    set({ connected: false });
  },
}));
