// The live map (adapted from AgentHire's NightMap), now the console's ground: the request point,
// the 5 km search ring, and the licensed centres. Ranked centres carry their rank; a centre pulses
// cyan while it is being called, then turns green or red from its verified outcome. Simulated
// answers carry a dashed ring. A pin and its answer tile are one object: hovering a tile lifts its
// pin, and tapping a pin brings its tile into view (onSelect).
// Leaflet with Esri's dark grey canvas: no key needed, only the credit line.

import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { Pin } from "../api";
import { OUTCOMES } from "../labels";
import { HOLD, type CallView, type RankedRow } from "../view";

const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas";
const BASE = `${ESRI}/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}`;
const LABELS = `${ESRI}/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}`;
const CREDIT = "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors";

export interface Pad { l: number; r: number; t: number; b: number }

interface Props {
  center: { lat: number; lng: number } | null;
  radiusKm: number;
  pins: Pin[];
  ranked: RankedRow[];
  calls: CallView[];
  focus: string | null;
  onSelect: (facilityId: string) => void;
  pad: Pad;
}

function state(pin: Pin, rank: number, call: CallView | undefined, calling: boolean): { cls: string; text: string } {
  if (call?.outcome) return { cls: call.outcome === "available" ? "ok" : "no", text: OUTCOMES[call.outcome] ?? call.outcome };
  if (call) return { cls: "calling", text: "Being called now" };
  if (rank > 0) return { cls: `ranked ${calling ? "dim" : ""}`, text: calling ? `Ranked #${rank}, not called` : `Ranked #${rank}` };
  if (pin.latest) return { cls: `recent-${pin.latest.outcome === "available" ? "ok" : "no"}`, text: "Earlier answer" };
  return { cls: "", text: "Licensed blood centre" };
}

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

export function LiveMap({ center, radiusKm, pins, ranked, calls, focus, onSelect, pad }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const here = useRef<L.LayerGroup | null>(null);
  const ring = useRef<L.Circle | null>(null);
  const markers = useRef(new Map<string, L.Marker>());
  const padRef = useRef(pad);
  const selectRef = useRef(onSelect);
  padRef.current = pad;
  selectRef.current = onSelect;

  const fit = () => {
    const m = map.current;
    if (!m || !ring.current) return;
    const p = padRef.current;
    m.fitBounds(ring.current.getBounds(), { paddingTopLeft: [p.l, p.t], paddingBottomRight: [p.r, p.b], animate: false });
  };

  useEffect(() => {
    if (!box.current) return;
    const m = L.map(box.current, { zoomControl: false, attributionControl: true }).setView([17.4, 78.45], 11);
    m.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    L.tileLayer(BASE, { attribution: CREDIT, maxZoom: 16 }).addTo(m);
    L.tileLayer(LABELS, { maxZoom: 16, opacity: 0.8 }).addTo(m);
    L.control.zoom({ position: "topright" }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    here.current = L.layerGroup().addTo(m);
    map.current = m;
    // Leaflet does not notice its box changing size (window resize, the phone map growing): tell it,
    // and re-fit the search area when the box was too small to fit it before (critique F21).
    let last = { w: box.current.clientWidth, h: box.current.clientHeight };
    const resize = new ResizeObserver(() => {
      const el = box.current;
      if (!el) return;
      const now = { w: el.clientWidth, h: el.clientHeight };
      m.invalidateSize();
      if (Math.abs(now.w - last.w) > 40 || Math.abs(now.h - last.h) > 40) fit();
      last = now;
    });
    resize.observe(box.current);
    return () => {
      resize.disconnect();
      m.remove();
      map.current = null;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!here.current) return;
    here.current.clearLayers();
    ring.current = null;
    if (!center) return;
    ring.current = L.circle([center.lat, center.lng], {
      radius: radiusKm * 1000, color: "#eef2f7", weight: 1.25, opacity: 0.55, dashArray: "5 8", fill: true,
      fillColor: "#3ad7f0", fillOpacity: 0.05, interactive: false,
    }).addTo(here.current);
    L.marker([center.lat, center.lng], {
      icon: L.divIcon({ className: "", html: '<div class="me"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
      interactive: false, zIndexOffset: 1000, keyboard: false,
    }).bindTooltip("You asked near here", { direction: "top" }).addTo(here.current);
    fit();
  }, [center?.lat, center?.lng, radiusKm]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { fit(); }, [pad.l, pad.r, pad.t, pad.b]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!layer.current) return;
    layer.current.clearLayers();
    markers.current.clear();
    const rankOf = new Map(ranked.map((r, i) => [r.facility_id, i + 1]));
    // The map shows availability; the call back for a hold is shown on the answers instead.
    const callOf = new Map(calls.filter((c) => c.kind !== HOLD).map((c) => [c.facilityId, c]));
    const calling = callOf.size > 0;
    for (const pin of pins) {
      const rank = rankOf.get(pin.id) ?? 0;
      const call = callOf.get(pin.id);
      const { cls, text } = state(pin, rank, call, calling);
      const sim = call?.simulated ? "sim" : "";
      const html = `<div class="pin ${cls} ${sim}">${rank ? `<span>${rank}</span>` : ""}</div>`;
      const size = rank || call ? 26 : 10;
      const marker = L.marker([pin.lat, pin.lng], {
        icon: L.divIcon({ className: "", html, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }),
        title: pin.name, riseOnHover: true, zIndexOffset: call ? 500 : rank ? 300 : 0, keyboard: !!call,
      }).bindTooltip(`<b>${esc(pin.name)}</b><br><small>${text}${call?.simulated ? " · simulated blood bank" : ""}</small>`, { direction: "top" });
      if (call) marker.on("click", () => selectRef.current(pin.id));
      marker.addTo(layer.current);
      markers.current.set(pin.id, marker);
    }
  }, [pins, ranked, calls]);

  // The signature link: the focused centre's pin grows and shows its name.
  useEffect(() => {
    if (!focus) return;
    const marker = markers.current.get(focus);
    const el = marker?.getElement()?.querySelector(".pin");
    el?.classList.add("focus");
    marker?.openTooltip();
    return () => {
      el?.classList.remove("focus");
      marker?.closeTooltip();
    };
  }, [focus, pins, ranked, calls]);

  const simulated = calls.some((c) => c.simulated);
  // Two even rows, so no key is left alone on a line in the narrow gap between the rails.
  const columns = simulated ? 3 : 2;
  return (
    <>
      <div ref={box} className="map" role="img" aria-label="Map of licensed blood centres near the request" />
      {(ranked.length > 0 || calls.length > 0) && <div className="legend glass" aria-hidden
                                                       style={{ gridTemplateColumns: `repeat(${columns}, auto)` }}>
        <span><i className="pin ranked" /> ranked</span>
        <span><i className="pin calling" /> being called</span>
        <span><i className="pin ok" /> has it</span>
        <span><i className="pin no" /> none</span>
        {simulated && <span><i className="sim-key" /> simulated</span>}
      </div>}
    </>
  );
}
