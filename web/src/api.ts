// Types and calls for the LifeCall API (build/LLD.md section 10). The dev server proxies /api
// to the API (tunnelled from the VM); in production Caddy serves both on one origin.

export type Lang = "te" | "hi" | "en";

export interface Intake {
  group: string | null;
  component: string | null;
  units: number | null;
  area_text: string | null;
  urgency: "now" | "today";
  language: Lang;
  transcript: string;
  missing: string[];
  lat: number | null;
  lng: number | null;
  place_name: string | null;
}

export interface Confirmed {
  group: string;
  component: string;
  units: number;
  area_text: string;
  lat: number;
  lng: number;
  urgency: "now" | "today";
  language: Lang;
  transcript: string;
  call_mode?: "demo" | "my_phone" | "real";
  judge_phone?: string;
}

export interface Located {
  lat: number;
  lng: number;
  place_name: string | null;
  inside: boolean;
  km_from_city: number;
}

export interface LcEvent {
  request_id: string;
  seq: number;
  type: string;
  payload: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  call_id: string | null;
  at: string;
}

export interface Pin {
  id: string;
  name: string;
  lat: number;
  lng: number;
  type: string | null;
  district: string | null;
  latest: { outcome: string; simulated: boolean; summary: string } | null;
}

export interface Snapshot {
  request: {
    id: string;
    status: string;
    need: { group: string; component: string; units: number };
    area_text: string;
    lat: number;
    lng: number;
    start_language: Lang;
    transcript?: string;
  };
  calls: unknown[];
}

export interface HoldApproval {
  facility_id: string;
  requester_name: string;
  consent: boolean;
  requester_phone: string;
  share_phone: boolean;
  send_without_hold: boolean;
}

export interface Safeguards {
  test_mode: boolean;
  switch_locked: boolean;
  real_calls: number;
  judge: { enabled: boolean; real_per_request: number; real_live_max: number; real_requests_per_day: number;
           phone_requests_per_day: number; phone_requests_per_number: number };
  simulated_calls: number;
  max_calls_per_request: number;
  allow_list: number;
  sms_enabled: boolean;
  max_sms_per_request: number;
  answer_expiry_min: number;
  keep_days: Record<string, number>;
  call_log_files_days: number;
  audit: { action: string; allowed?: boolean; reason?: string; mode?: string; preview_only?: boolean;
           facility: string; at: string }[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail = `${res.status}`;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep the status code */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  parseText: (text: string) => call<Intake>("/api/requests/parse", json({ text })),
  parseAudio: (audio: Blob) => {
    const form = new FormData();
    form.append("audio", audio, "request.webm");
    return call<Intake>("/api/requests/parse", { method: "POST", body: form });
  },
  locatePoint: (lat: number, lng: number) =>
    call<Located>(`/api/locate?lat=${lat.toFixed(3)}&lng=${lng.toFixed(3)}`),
  locateArea: (q: string) => call<Located>(`/api/locate?q=${encodeURIComponent(q)}`),
  create: (body: Confirmed) => call<{ request_id: string }>("/api/requests", json(body)),
  snapshot: (id: string) => call<Snapshot>(`/api/requests/${encodeURIComponent(id)}`),
  facilities: (group?: string, component?: string) =>
    call<{ facilities: Pin[] }>(
      `/api/facilities${group && component ? `?group=${encodeURIComponent(group)}&component=${component}` : ""}`,
    ),
  hold: (id: string, body: HoldApproval) =>
    call<{ status: string }>(`/api/requests/${encodeURIComponent(id)}/hold`, json(body)),
  safeguards: () => call<Safeguards>("/api/safeguards"),
  mode: () => call<{ test_mode: boolean; switch_locked: boolean }>("/api/mode"),
  setMode: (test_mode: boolean, pin: string) => call<{ test_mode: boolean }>("/api/mode", json({ test_mode, pin })),
};
