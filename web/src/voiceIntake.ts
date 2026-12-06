// The voice intake: a LiveKit room with LifeCall's intake agent (Gemini Live). The agent speaks
// and asks for what is missing; each change it saves arrives on the "lifecall.intake" data topic
// and fills the request's chips; both sides' words arrive as live transcripts. Nothing is called
// from here: the person still taps Confirm.

import { useCallback, useEffect, useRef, useState } from "react";
// The LiveKit SDK is loaded on the first tap, so the page itself stays light on a phone.
import type { Participant, RemoteTrack, Room } from "livekit-client";

export interface IntakeUpdate {
  type: "update";
  group: string | null;
  component: string | null;
  units: number | null;
  urgency: "now" | "today";
  area: string | null;
  missing: string[];
}

export interface TalkLine { id: string; who: "agent" | "you"; text: string }
export type TalkStatus = "idle" | "connecting" | "live" | "ended" | "error";
export type AgentState = "listening" | "thinking" | "speaking" | "";

const TOPIC = "lifecall.intake";
const AGENT_WAIT_MS = 15_000;
export const AGENT_MISSING = "LifeCall did not join the conversation. Tap Talk to LifeCall to try again, or type the request.";

/** Lines in order; a segment's line shows its latest text. A transcript segment can arrive as
 *  several streams, each carrying the whole text so far (the person's words, as recognition
 *  firms up), so a stream's text replaces the line's rather than adding to it (pure, for tests). */
export function setLine(lines: TalkLine[], id: string, who: TalkLine["who"], text: string): TalkLine[] {
  const i = lines.findIndex((l) => l.id === id);
  if (i < 0) return [...lines, { id, who, text }];
  const next = lines.slice();
  next[i] = { ...next[i], text };
  return next;
}

/** What the person said, for the request's "Heard" line. */
export function heardText(lines: TalkLine[]): string {
  return lines.filter((l) => l.who === "you").map((l) => l.text.trim()).filter(Boolean).join(" ");
}

/** Plain words for why the talk could not start (critique F31's pattern). */
export function talkProblem(err: unknown): string {
  const name = (err as DOMException)?.name;
  const msg = (err as Error)?.message ?? "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "The microphone is blocked. Allow it in your browser's site settings, or type the request.";
  if (name === "NotFoundError") return "No microphone was found. Type the request instead.";
  if (msg.includes("talking with others")) return "LifeCall is talking with other people right now. Type the request, or try again in a minute.";
  return "LifeCall's voice could not start. Type the request instead.";
}

export function useVoiceIntake(onUpdate: (u: IntakeUpdate) => void) {
  const [status, setStatus] = useState<TalkStatus>("idle");
  const [lines, setLines] = useState<TalkLine[]>([]);
  const [agentState, setAgentState] = useState<AgentState>("");
  const [problem, setProblem] = useState<string | null>(null);
  const room = useRef<Room | null>(null);
  const updateRef = useRef(onUpdate);
  updateRef.current = onUpdate;

  const stop = useCallback(async () => {
    const r = room.current;
    room.current = null;
    if (r) await r.disconnect();
    setAgentState("");
    setStatus((s) => (s === "error" ? s : "ended"));
  }, []);

  const start = useCallback(async (area: string | null) => {
    if (room.current) return;
    setStatus("connecting");
    setProblem(null);
    setLines([]);
    try {
      const res = await fetch("/api/intake", { method: "POST", headers: { "Content-Type": "application/json" },
                                               body: JSON.stringify({ area }) });
      const body = await res.json();
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `${res.status}`);
      const { Room, RoomEvent, Track } = await import("livekit-client");
      const r = new Room({ adaptiveStream: false, dynacast: false });
      room.current = r;
      let micTrack = "";
      r.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind !== Track.Kind.Audio) return;
        const el = track.attach();
        el.className = "agent-audio";
        document.body.appendChild(el);
      });
      r.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => track.detach().forEach((el) => el.remove()));
      r.on(RoomEvent.DataReceived, (payload: Uint8Array, _p?: Participant, _k?: unknown, topic?: string) => {
        if (topic !== TOPIC) return;
        try {
          const msg = JSON.parse(new TextDecoder().decode(payload));
          if (msg.type === "update") updateRef.current(msg as IntakeUpdate);
          if (msg.type === "ended") void stop();
        } catch { /* one bad packet: the next update carries the whole state */ }
      });
      r.on(RoomEvent.ParticipantAttributesChanged, (changed: Record<string, string>, p: Participant) => {
        if (p.isAgent && "lk.agent.state" in changed) setAgentState(changed["lk.agent.state"] as AgentState);
      });
      r.on(RoomEvent.ParticipantDisconnected, (p: Participant) => { if (p.isAgent) void stop(); });
      r.on(RoomEvent.Disconnected, () => {
        room.current = null;
        setAgentState("");
        setStatus((s) => (s === "error" ? s : "ended"));
      });
      r.registerTextStreamHandler("lk.transcription", async (reader, from) => {
        const attrs = reader.info.attributes ?? {};
        const id = attrs["lk.segment_id"] ?? reader.info.id;
        const mine = from.identity === r.localParticipant.identity
          || (!!micTrack && attrs["lk.transcribed_track_id"] === micTrack);
        let text = "";
        for await (const chunk of reader) {
          text += chunk;
          const now = text;
          setLines((ls) => setLine(ls, id, mine ? "you" : "agent", now));
        }
      });
      await r.connect(body.url, body.token);
      await r.startAudio();
      await r.localParticipant.setMicrophoneEnabled(true);
      micTrack = r.localParticipant.getTrackPublication(Track.Source.Microphone)?.trackSid ?? "";
      setStatus("live");
      // If LifeCall is not in the room soon after this browser joined (it gave up waiting, or never
      // came), say so rather than showing "Listening…" to nobody.
      window.setTimeout(() => {
        if (room.current !== r) return;
        if ([...r.remoteParticipants.values()].some((p) => p.isAgent)) return;
        setProblem(AGENT_MISSING);
        setStatus("error");
        room.current = null;
        void r.disconnect();
      }, AGENT_WAIT_MS);
    } catch (err) {
      setProblem(talkProblem(err));
      setStatus("error");
      const r = room.current;
      room.current = null;
      if (r) await r.disconnect();
    }
  }, [stop]);

  useEffect(() => () => { void room.current?.disconnect(); }, []);

  return { status, lines, agentState, problem, start, stop };
}
