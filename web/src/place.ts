// Where to search: the requester's device location, found when the page opens, which they can
// change. A place named in the spoken or typed request takes over from it (the patient is often
// in a hospital across the city). Outside the prototype's region (Hyderabad), the console says
// so and offers a labelled demo location instead of an empty map.

export type Source = "device" | "typed" | "spoken" | "demo";

export interface Place {
  lat: number;
  lng: number;
  name: string | null;
  source: Source;
  accuracyM?: number;
}

export type Where =
  | { state: "asking" }
  | { state: "ready"; place: Place }
  | { state: "denied" }
  | { state: "unavailable" }
  | { state: "outside"; km: number };

/** The demo location offered to someone outside Hyderabad: always labelled as a demo. */
export const DEMO_PLACE: Place = { lat: 17.4401, lng: 78.3489, name: "Gachibowli", source: "demo" };

/** "within about 40 m", "within about 1.2 km": how far off the browser says its fix may be. */
export function accuracyText(m: number): string {
  if (m < 1000) return `within about ${Math.max(10, Math.round(m / 10) * 10)} m`;
  return `within about ${(m / 1000).toFixed(1).replace(/\.0$/, "")} km`;
}

/** The name shown in the card, the read-back and the request: the area, or "your location". */
export function placeLabel(p: Place): string {
  return p.name ?? "your location";
}

/** The short source shown beside the place in the one-line card. A device fix is only qualified
 *  when it may be off by more than half a kilometre, which would change which centres are near. */
export function sourceShort(p: Place): string {
  switch (p.source) {
    case "device":
      return p.accuracyM && p.accuracyM > 500 ? `your location, ${accuracyText(p.accuracyM)}` : "your location";
    case "typed":
      return "typed by you";
    case "spoken":
      return "from your request";
    case "demo":
      return "demo location";
  }
}

/** "You're about 570 km from Hyderabad." Rounded, because a laptop's fix can be well off. */
export function outsideText(km: number): string {
  const shown = km < 100 ? Math.round(km) : Math.round(km / 10) * 10;
  return `You're about ${shown} km from Hyderabad.`;
}

/** A browser geolocation error code as the card's state: 1 is "permission denied". */
export function geoState(code: number): "denied" | "unavailable" {
  return code === 1 ? "denied" : "unavailable";
}
