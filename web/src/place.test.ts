import { describe, expect, it } from "vitest";
import { accuracyText, DEMO_PLACE, geoState, outsideText, placeLabel, sourceShort } from "./place";

describe("the location card's words", () => {
  it("says how far off the device's fix may be, in metres or kilometres", () => {
    expect(accuracyText(4)).toBe("within about 10 m");
    expect(accuracyText(143)).toBe("within about 140 m");
    expect(accuracyText(1240)).toBe("within about 1.2 km");
    expect(accuracyText(3000)).toBe("within about 3 km");
  });

  it("names the area, or says 'your location' when Google has no name", () => {
    expect(placeLabel({ lat: 17.44, lng: 78.35, name: "Gachibowli", source: "device" })).toBe("Gachibowli");
    expect(placeLabel({ lat: 17.44, lng: 78.35, name: null, source: "device" })).toBe("your location");
  });

  it("always labels the demo location as a demo", () => {
    expect(sourceShort(DEMO_PLACE)).toBe("demo location");
    // A close fix needs no qualifier; one that may be off by over half a kilometre says so.
    expect(sourceShort({ ...DEMO_PLACE, source: "device", accuracyM: 50 })).toBe("your location");
    expect(sourceShort({ ...DEMO_PLACE, source: "device", accuracyM: 1240 })).toBe("your location, within about 1.2 km");
  });

  it("rounds the distance from Hyderabad, and treats only code 1 as location turned off", () => {
    expect(outsideText(568.4)).toBe("You're about 570 km from Hyderabad.");
    expect(outsideText(72.6)).toBe("You're about 73 km from Hyderabad.");
    expect(geoState(1)).toBe("denied");
    expect(geoState(2)).toBe("unavailable");
    expect(geoState(3)).toBe("unavailable");
  });
});
