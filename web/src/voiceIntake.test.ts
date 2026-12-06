import { describe, expect, it } from "vitest";
import { heardText, setLine, talkProblem } from "./voiceIntake";

describe("the live conversation's lines", () => {
  it("shows each segment's latest text, in the order the segments began", () => {
    let lines = setLine([], "a1", "agent", "Hello, ");
    lines = setLine(lines, "u1", "you", "I am looking for AB");
    lines = setLine(lines, "a1", "agent", "Hello, what did the doctor ask for?");
    // A second stream for the same segment carries the whole sentence again: it replaces, never repeats.
    lines = setLine(lines, "u1", "you", "I am looking for AB blood group. Two units.");
    lines = setLine(lines, "u1", "you", "I am looking for AB blood group. Two units.");
    expect(lines).toEqual([
      { id: "a1", who: "agent", text: "Hello, what did the doctor ask for?" },
      { id: "u1", who: "you", text: "I am looking for AB blood group. Two units." },
    ]);
  });

  it("takes the request's words from the person's lines only", () => {
    const lines = [{ id: "a", who: "agent" as const, text: "Which group?" }, { id: "b", who: "you" as const, text: " AB positive " },
                   { id: "c", who: "you" as const, text: "two units" }];
    expect(heardText(lines)).toBe("AB positive two units");
  });

  it("says what to do when the voice cannot start", () => {
    expect(talkProblem(new DOMException("x", "NotAllowedError"))).toMatch(/microphone is blocked/);
    expect(talkProblem(new Error("LifeCall is talking with others right now"))).toMatch(/other people/);
    expect(talkProblem(new Error("boom"))).toMatch(/Type the request/);
  });
});
