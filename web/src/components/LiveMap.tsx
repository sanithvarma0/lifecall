// The live map (adapted from AgentHire's NightMap): the request point, the search ring, and the
// licensed centres. Ranked centres carry their rank; a centre turns amber while it is being
// called, then green or red from its verified outcome. Simulated answers have a dashed ring.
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

interface Props {
  center: { lat: number; lng: number } | null;
  radiusKm: number;
  pins: Pin[];
  ranked: RankedRow[];
  calls: CallView[];
}

function state(pin: Pin, rank: number, call: CallView | undefined): { cls: string; text: string } {
  if (call?.outcome) return { cls: call.outcome === "available" ? "ok" : "no", text: OUTCOMES[call.outcome] ?? call.outcome };
  if (call) return { cls: "calling", text: "Being called" };
  if (rank > 0) return { cls: "ranked", text: `Ranked #${rank}` };
  if (pin.latest) return { cls: `recent-${pin.latest.outcome === "available" ? "ok" : "no"}`, text: "Earlier result" };
  return { cls: "", text: "Licensed blood centre" };
}

export function LiveMap({ center, radiusKm, pins, ranked, calls }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const here = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const m = L.map(box.current, { zoomControl: false, attributionControl: true }).setView([17.4, 78.45], 11);
    L.tileLayer(BASE, { attribution: CREDIT, maxZoom: 16 }).addTo(m);
    L.tileLayer(LABELS, { maxZoom: 16, opacity: 0.8 }).addTo(m);
    L.control.zoom({ position: "bottomright" }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    here.current = L.layerGroup().addTo(m);
    map.current = m;
    // Leaflet does not notice its box changing size (window resize, panels opening): tell it.
    const resize = new ResizeObserver(() => m.invalidateSize());
    resize.observe(box.current);
    return () => {
      resize.disconnect();
      m.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || !here.current) return;
    here.current.clearLayers();
    if (!center) return;
    const ring = L.circle([center.lat, center.lng], {
      radius: radiusKm * 1000, color: "#e5484d", weight: 1.5, opacity: 0.55, dashArray: "6 8", fill: true,
      fillColor: "#e5484d", fillOpacity: 0.04, interactive: false,
    }).addTo(here.current);
    L.marker([center.lat, center.lng], {
      icon: L.divIcon({ className: "", html: '<div class="me"></div>', iconSize: [18, 18], iconAnchor: [9, 9] }),
      interactive: false, zIndexOffset: 1000,
    }).addTo(here.current);
    m.fitBounds(ring.getBounds(), { padding: [16, 16] });
  }, [center?.lat, center?.lng, radiusKm]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!layer.current) return;
    layer.current.clearLayers();
    const rankOf = new Map(ranked.map((r, i) => [r.facility_id, i + 1]));
    // The map shows availability; a hold call is shown on the result card instead.
    const callOf = new Map(calls.filter((c) => c.kind !== HOLD).map((c) => [c.facilityId, c]));
    for (const pin of pins) {
      const rank = rankOf.get(pin.id) ?? 0;
      const call = callOf.get(pin.id);
      const { cls, text } = state(pin, rank, call);
      const sim = call?.simulated ? "sim" : "";
      const html = `<div class="pin ${cls} ${sim}">${rank ? `<span>${rank}</span>` : ""}</div>`;
      const size = rank || call ? 26 : 12;
      L.marker([pin.lat, pin.lng], {
        icon: L.divIcon({ className: "", html, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }),
        title: pin.name, riseOnHover: true, zIndexOffset: call ? 500 : rank ? 300 : 0,
      }).bindTooltip(`<b>${pin.name}</b><br>${text}${call?.simulated ? " · simulated" : ""}`, { direction: "top" })
        .addTo(layer.current);
    }
  }, [pins, ranked, calls]);

  return (
    <div className="map-wrap">
      <div ref={box} className="map" role="img" aria-label="Map of licensed blood centres near the request" />
      <div className="legend">
        <span><i className="pin ranked" /> ranked</span>
        <span><i className="pin calling" /> being called</span>
        <span><i className="pin ok" /> available</span>
        <span><i className="pin no" /> not available</span>
        <span><i className="pin ok sim" /> simulated</span>
      </div>
    </div>
  );
}
