// The location card at the top of the request: where LifeCall will search, where that came from,
// and a way to change it. It stays above Confirm, so nobody calls near the wrong place.

import { useState } from "react";
import { Loader2, LocateFixed, MapPin, MapPinOff, Search } from "lucide-react";
import { api } from "../api";
import { DEMO_PLACE, outsideText, placeLabel, sourceShort, type Place, type Where } from "../place";

interface Props {
  where: Where;
  device: Place | null;
  note: string | null;
  onChange: (place: Place) => void;
  disabled: boolean;
}

export function WhereCard({ where, device, note, onChange, disabled }: Props) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [finding, setFinding] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const find = async () => {
    const q = text.trim();
    if (!q || finding) return;
    setFinding(true);
    setProblem(null);
    try {
      const found = await api.locateArea(q);
      onChange({ lat: found.lat, lng: found.lng, name: found.place_name ?? q, source: "typed" });
      setEditing(false);
      setText("");
    } catch (err) {
      setProblem((err as Error).message.includes("not found")
        ? `“${q}” was not found near Hyderabad. Try a nearby locality or a hospital's name.`
        : "The area could not be looked up. Try again.");
    } finally {
      setFinding(false);
    }
  };

  // With no place to fall back on, the box is open without asking.
  const open = editing || where.state === "denied" || where.state === "unavailable";
  const editor = open && (
    <div className="where-edit">
      <div className="area-row">
        <input className="field" value={text} onChange={(e) => setText(e.target.value)} disabled={disabled || finding}
               aria-label="Area in Hyderabad where you need the blood"
               placeholder="Area or hospital, e.g. Kukatpally"
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void find(); } }} autoFocus={editing} />
        <button className="btn btn-quiet" onClick={() => void find()} disabled={disabled || finding || !text.trim()}>
          {finding ? <Loader2 className="spin" size={16} aria-hidden /> : <Search size={16} aria-hidden />} Find
        </button>
      </div>
      {problem && <p className="where-problem" role="alert">{problem}</p>}
      {editing && where.state === "ready" && (
        <button className="btn-link small" onClick={() => { setEditing(false); setProblem(null); }}>Cancel</button>
      )}
    </div>
  );

  if (where.state === "asking") {
    return (
      <div className="where" role="status">
        <div className="where-line">
          <Loader2 className="spin" size={18} aria-hidden />
          <span className="where-main">Finding where you are, to search blood centres nearby…</span>
        </div>
        {!editing && <button className="btn-link small" onClick={() => setEditing(true)}>Type an area instead</button>}
        {editor}
      </div>
    );
  }

  if (where.state === "outside") {
    return (
      <div className="where warn" role="status">
        <div className="where-line">
          <MapPinOff size={18} aria-hidden />
          <span className="where-main"><b>{outsideText(where.km)}</b>
            <small>This prototype covers Hyderabad only.</small></span>
        </div>
        {!editing && (
          <div className="where-actions">
            <button className="btn btn-quiet" onClick={() => onChange(DEMO_PLACE)} disabled={disabled}>
              <MapPin size={16} aria-hidden /> Use Gachibowli for the demo
            </button>
            <button className="btn-link small" onClick={() => setEditing(true)}>Type a Hyderabad area</button>
          </div>
        )}
        {editor}
      </div>
    );
  }

  if (where.state === "denied" || where.state === "unavailable") {
    return (
      <div className="where warn" role="status">
        <div className="where-line">
          <MapPinOff size={18} aria-hidden />
          <span className="where-main">
            <b>{where.state === "denied" ? "Location is off for this site." : "Your location could not be found."}</b>
            <small>Type the area where you need the blood.</small></span>
        </div>
        {editor}
      </div>
    );
  }

  const place = where.place;
  return (
    <div className="where" role="status" aria-live="polite">
      <div className="where-line">
        <MapPin size={18} aria-hidden className="where-pin" />
        <span className="where-main one"><b>Near {placeLabel(place)}</b> <small>· {sourceShort(place)}</small></span>
        {!editing && <button className="btn-link small" onClick={() => setEditing(true)} disabled={disabled} aria-label="Change the area">Edit</button>}
      </div>
      {note && <p className="where-problem">{note}</p>}
      {!editing && device && place.source !== "device" && (
        <button className="btn-link small" onClick={() => onChange(device)} disabled={disabled}>
          <LocateFixed size={16} aria-hidden /> Use my location instead
        </button>
      )}
      {editor}
    </div>
  );
}
