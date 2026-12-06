---
name: LifeCall
description: Blood, found by phone and proven in the blood bank's own words, on dark glass over a night map of Hyderabad.
colors:
  ground: "#06080c"
  map-ground: "#101215"
  glass: "rgba(11, 15, 22, 0.84)"
  glass-strong: "rgba(13, 18, 26, 0.94)"
  glass-solid-phone: "#0e131b"
  glass-edge: "rgba(255, 255, 255, 0.10)"
  glass-hi: "rgba(255, 255, 255, 0.06)"
  well: "rgba(255, 255, 255, 0.05)"
  well-hover: "rgba(255, 255, 255, 0.09)"
  well-edge: "rgba(255, 255, 255, 0.14)"
  field: "rgba(0, 0, 0, 0.35)"
  badge: "rgba(11, 15, 22, 0.9)"
  badge-ink: "#ffffff"
  text: "#eef2f7"
  muted: "#b4bdca"
  faint: "#929cab"
  action: "#eef2f7"
  action-hover: "#ffffff"
  action-ink: "#0b0f16"
  focus: "rgba(255, 255, 255, 0.85)"
  cyan: "#3ad7f0"
  cyan-ink: "#03161b"
  cyan-wash: "rgba(58, 215, 240, 0.10)"
  green: "#3ee08f"
  green-ink: "#03190d"
  green-wash: "rgba(62, 224, 143, 0.10)"
  red: "#ff6b78"
  red-ink: "#22050a"
  red-wash: "rgba(255, 107, 120, 0.10)"
  amber: "#ffb547"
  amber-ink: "#1d1203"
  amber-wash: "rgba(255, 181, 71, 0.12)"
  brand: "#ff4d5e"
typography:
  display:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "2.125rem"
    fontWeight: 720
    lineHeight: 1.12
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 720
    lineHeight: 1.15
    letterSpacing: "-0.015em"
    fontFeature: "tnum"
  title:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.25
  body:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  body-sm:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 650
    lineHeight: 1.4
    letterSpacing: "0.01em"
  button:
    fontFamily: "Hanken Grotesk Variable, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.2
  quote:
    fontFamily: "Noto Sans Telugu Variable, Noto Sans Devanagari Variable, Hanken Grotesk Variable, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 500
    lineHeight: 1.55
  quote-lead:
    fontFamily: "Noto Sans Telugu Variable, Noto Sans Devanagari Variable, Hanken Grotesk Variable, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 500
    lineHeight: 1.55
  quote-fact:
    fontFamily: "Noto Sans Telugu Variable, Noto Sans Devanagari Variable, Hanken Grotesk Variable, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  sm: "10px"
  control: "12px"
  md: "14px"
  hero: "16px"
  lg: "20px"
  pill: "999px"
spacing:
  gap: "16px"
  gap-phone: "12px"
  inset: "12px"
  tile: "18px"
  panel: "22px"
  panel-phone: "18px"
  rail-left: "440px"
  rail-right: "clamp(480px, 42vw, 660px)"
components:
  glass-panel:
    backgroundColor: "{colors.glass}"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
    padding: "{spacing.panel}"
  centre-tile:
    backgroundColor: "{colors.glass}"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
    padding: "{spacing.tile}"
  top-bar:
    backgroundColor: "{colors.glass}"
    textColor: "{colors.text}"
    rounded: "{rounded.hero}"
    height: "52px"
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.action-ink}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "0 18px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.action-hover}"
    textColor: "{colors.action-ink}"
  button-quiet:
    backgroundColor: "{colors.well}"
    textColor: "{colors.text}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: "0 18px"
    height: "44px"
  button-quiet-hover:
    backgroundColor: "{colors.well-hover}"
  mic-button:
    backgroundColor: "{colors.action}"
    textColor: "{colors.action-ink}"
    rounded: "{rounded.hero}"
    height: "64px"
    width: "100%"
  mic-button-recording:
    backgroundColor: "{colors.red}"
    textColor: "{colors.red-ink}"
  field:
    backgroundColor: "{colors.field}"
    textColor: "{colors.text}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: "12px 14px"
    height: "48px"
  pill-calling:
    backgroundColor: "{colors.cyan-wash}"
    textColor: "{colors.cyan}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "4px 10px"
  pill-ok:
    backgroundColor: "{colors.green-wash}"
    textColor: "{colors.green}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "4px 10px"
  pill-no:
    backgroundColor: "{colors.red-wash}"
    textColor: "{colors.red}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "4px 10px"
  pill-idle:
    backgroundColor: "{colors.well}"
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "4px 10px"
  tag-simulated:
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "3px 9px"
  test-mode-strip:
    backgroundColor: "{colors.amber-wash}"
    textColor: "{colors.amber}"
    rounded: "{rounded.sm}"
    padding: "6px 12px"
  rank-badge:
    backgroundColor: "{colors.badge}"
    textColor: "{colors.badge-ink}"
    rounded: "{rounded.pill}"
    size: "26px"
  rank-badge-calling:
    backgroundColor: "{colors.cyan}"
    textColor: "{colors.cyan-ink}"
  rank-badge-ok:
    backgroundColor: "{colors.green}"
    textColor: "{colors.green-ink}"
  rank-badge-no:
    backgroundColor: "{colors.red}"
    textColor: "{colors.red-ink}"
  go-here-card:
    backgroundColor: "{colors.glass}"
    textColor: "{colors.text}"
    rounded: "{rounded.lg}"
    padding: "{spacing.panel}"
---

# Design System: LifeCall

## Overview

**Creative North Star: "Proof on Glass Over the City"**

The ground is a dimmed night map of Hyderabad, full-bleed on wide screens. Everything a person reads or touches sits on dense, frosted dark-glass panels floating over that map: the request on a left rail, the answers on a right rail as a bento of centre tiles. The map is not decoration; each tile's centre is a numbered pin on it, and pin and tile are one object.

Colour is almost absent. Text is solid near-white, never glowing. Neon appears only to say what state a call is in: cyan while it is being called, green when the blood bank's words confirm it, red when there is none, amber for test mode. Actions do not borrow any of those colours; they are one near-white fill with dark ink. The loudest thing on any answer is the blood bank's own sentence, set in its own script at reading size, with a small line saying it was checked against the call.

The family comes first: one large next step at a time (speak, confirm, ask them to keep it aside, open in Maps). The judges' material (agent steps, transcripts, ranked summary, Safeguards) is always one tap away in collapsed sections, never in the family's path.

**Key Characteristics:**
- Night map as the only ground; dark glass with a hairline light edge and a soft drop shadow as the only surface.
- Neon is status, nothing else; actions are near-white.
- Bento of centre tiles, best confirmed answer widest; each tile's rank badge mirrors its map pin.
- Quotes in Noto Sans Telugu / Devanagari lead every answer.
- Simulated things wear a dashed outline, everywhere, always.

## Colors

A near-black, blue-tinted neutral world with four status neons and one near-white action.

### Primary
- **Calling Cyan** (`cyan`): a call that is live right now: the calling pill, the status-line dot, the calling rank badge and pin, "Heard so far" live facts, the running agent step. Its wash (`cyan-wash`) fills the calling pill.
- **Confirmed Green** (`green`): a fact proven by the transcript: the available pill, the answer headline, rank badge and pin, the Go here card's edge and "Kept aside" line, the shield beside every quote caption, marked words in a transcript.

### Secondary
- **None Red** (`red`): "none in stock" or a refused hold; also errors, the test-mode-off warning, and the microphone while recording.
- **Test-mode Amber** (`amber`): the always-on test-mode strip, missing fields the person must fill, "Not confirmed" notes, the Safeguards hero.

### Tertiary
- **Droplet Red** (`brand`): the LifeCall droplet in the top bar only.

### Neutral
- **Night Ground** (`ground`) and **Map Ground** (`map-ground`): page and map backgrounds behind the tiles.
- **Dark Glass** (`glass`, `glass-strong`, `glass-solid-phone`): every panel; strong where blur is unsupported and for dialogs and tooltips; fully solid on phones.
- **Hairline Edge** (`glass-edge`) and **Top Light** (`glass-hi`): the panel border and its 1px inner top highlight; also every in-panel divider.
- **Well** (`well`, `well-hover`, `well-edge`) and **Field** (`field`): quiet buttons, example chips, cards inside dialogs; inputs and selects.
- **Moon Text** (`text`), **Muted** (`muted`), **Faint** (`faint`): body, secondary copy and labels, placeholders and the reference id.
- **Action** (`action`, `action-hover`, `action-ink`): the one fill for primary actions, with dark ink.
- **Focus** (`focus`): the white focus ring.

### Named Rules
**The Status-Only Neon Rule.** Cyan, green, red and amber describe the state of a call, a fact or the system. They never fill an action, never decorate, never brand.

**The One Action Colour Rule.** Every primary action (Tap and speak, Ask them to keep it aside, Call them back, Open in Maps) is the near-white `action` fill with `action-ink`. Secondary actions are the quiet well button. Focus is white.

**The Washed Status Rule.** Status on a surface is a 10-12% wash of the neon plus a 1px border in the neon (or the neon at 30-55% alpha); full-strength neon fills are reserved for small marks (dots, rank badges, pins).

## Typography

**Display / UI Font:** Hanken Grotesk Variable (with Segoe UI, system-ui)
**Script Font:** Noto Sans Telugu Variable, then Noto Sans Devanagari Variable, then the UI font
All three are self-hosted through Fontsource; nothing loads from a font CDN.

**Character:** A plain, slightly warm grotesk with heavy variable weights (650-750) for headings and status, paired with Noto scripts so the blood bank's Telugu or Hindi reads as naturally as the English around it.

### Hierarchy
- **Display** (720, 34px, 1.12): "What did the doctor ask for?" and "Go to [centre]" (750). Drops to 26px under 1280px for the ask title and 28px on phones; the Go here title drops to 26px on phones.
- **Headline** (720, 26px, 1.15, tabular figures): a tile's answer ("30 units in stock"), green when confirmed; 34px on the lead tile (26px on phones). The confirmed request line uses the same size.
- **Title** (700, 20px, 1.25): centre names on tiles, the Answers heading; the status line is 20px at 650.
- **Body** (400, 16px, 1.5) and **Body-sm** (14px): copy, help, transcripts.
- **Label** (650, 13px): pills, fact names, tags, captions, legend.
- **Quote** (500, 19px, 1.55; 22px on the lead tile): the blood bank's words that prove the headline. Facts below use the 14px muted quote.

### Named Rules
**The Their-Words-First Rule.** Every answer's proving quote sits directly under its headline, before other facts, actions, transcripts or the summary, in the script font at reading size, with a green-shield caption that says it was checked against the call ("Their words, checked against the call"). One caption per card: the quotes under other facts in the same card ("Bring" and the rest) are smaller and muted, with no caption of their own.

**The Say-It-Once Rule.** Each screen states the request, the reassurance and the proof caption once. The request is one summary line ("2 units · AB positive · Packed red cells (PRBC) · now"); its fields open only on Edit or when something typed is missing. "Nothing is called until you confirm" shows until the request is ready; then "Answers usually come in about 2 minutes" sits under Confirm instead. Explanations (what PRBC is, the caller's first language, the agent's steps and ranked summary) are one tap away.

**The No-Kicker Rule.** No eyebrow or kicker text above a heading. A heading states its subject itself.

## Layout

Wide screens (1024px and up): the map is fixed and full-bleed; a 52px glass top bar floats 12px from the edges; two fixed, independently scrolling rails float 12px from the edges below it: left (440px) for the request, status and agent steps; right (clamped 480-660px, 42vw) for the answers. Map controls, credit and the legend sit in the gap between the rails, and the map is fitted with padding so the 5 km ring lands in that gap. From 1024 to 1279px the rails narrow to 380px and 440px.

The bento is a container-query grid on the right rail: one column below 560px of rail width, two above. The lead tile (best confirmed answer), an open hold form, the Go here card, and an odd last tile span both columns.

Phones and tablets (below 1024px): one scrolling column. The top bar becomes sticky and full-width with the test-mode strip on its own row; the map becomes a 240px strip (62vh when "Bigger map" is tapped); the legend shows only over the bigger map; the example answer and the long test-mode clause are hidden; rails stack with a 12px gap. Once a centre keeps the units aside, the answers rail moves above the request.

Rhythm: 16px between panels (12px on phones), 22px panel padding (18px on phones), 18px tile padding, 8-14px inside groups. Tap targets are 44px minimum (40px for small chips and summaries).

## Elevation & Depth

Depth is glass over map: one elevation level for every panel, separated from the map by blur, tint, a hairline edge and a single soft shadow. There is no stacking of glass on glass; content inside a panel is set apart with wells and hairline dividers, not further shadows.

### Shadow Vocabulary
- **Glass lift** (`box-shadow: 0 18px 48px -12px rgba(0,0,0,0.6), 0 2px 6px rgba(0,0,0,0.35), inset 0 1px 0 rgba(255,255,255,0.06)`): every glass panel, plus `backdrop-filter: blur(20px) saturate(140%)`.
- **Calling glow** (`0 0 10px currentColor` on the pill dot, `0 0 14px` on the status dot, `0 0 18px` plus an expanding ring on the pin): live calling states only.
- **Focus ring** (`0 0 0 2px` white added to the glass lift): the tile linked to a hovered or focused pin.

### Named Rules
**The Live-Only Glow Rule.** Glow appears only on things being called right now. Confirmed, refused and idle marks are flat.

**The Dim Map, Bright Pins Rule.** Map tiles are filtered down (brightness 0.62, saturation 0.9; 0.75 on phones); pins, ring and labels are never dimmed.

**The Solid-on-Phones Rule.** Below 1024px glass loses its blur and becomes the solid phone glass, for legibility in harsh light.

## Shapes

Soft, consistent rounding: 20px on panels and tiles, 16px on the top bar and mic button, 14px on inner boxes (readback, notes, errors), 12px on buttons and fields, 10px on selects and chips, full pills for status and tags, circles for rank badges and pins. Borders are 1px hairlines; status raises a tile's border to its neon at 30-55% alpha.

The dashed line is reserved: a dashed border or dashed outline (offset 3px) means simulated. The amber dashed box means "not confirmed".

## Components

### Buttons
- **Shape:** 12px corners, 44px tall, 18px side padding, 600 weight; press nudges down 1px.
- **Primary:** near-white `action` with dark ink; hover goes pure white.
- **Quiet:** translucent well with a hairline edge; hover lightens the well.
- **Mic:** the hero action, full width, 64px, 16px corners, `action` fill; while recording it turns red and its icon pulses.
- **Link:** text-only (top bar Safeguards), 44px target.

### Status pills and tags
- **Pill:** 13px label, full round, 1px border in the current colour over its wash, with a 7px dot. Calling pulses; ok, no and idle are still.
- **Simulated tag:** muted text in a dashed pill. Every simulated call, example and Go here card carries one ("Simulated blood bank", "Simulated example").

### Cards / Containers
- **Glass panel:** see Elevation; 20px corners, 22px padding.
- **Centre tile:** 18px padding, 12px internal gap; border takes the status colour; arrives with a 10px rise. Order inside: header (rank badge, name, pill) → simulated tag and portal hint → headline → quote → other facts (never "In stock" again when the pill and headline already say it) → "Not confirmed: [facts]" → actions → transcript (open while live).
- **Compact tile:** once a centre keeps the units aside, the other centres shrink to header, simulated tag, headline, quote and "Read the call"; no portal hint or other facts.
- **Rank badge:** 26px circle matching the pin: dark with a light ring when ranked, cyan when calling, green or red with a dark ring when answered, plus the dashed outline when simulated.

### Inputs / Fields
- **Style:** dark field fill, 1px well edge, 12px corners, 48px (44px for chips).
- **Focus:** edge brightens to white at 60% with a 3px white haze; never a neon ring.
- **Missing:** amber edge over amber wash, with an amber note.
- **Request summary:** a well holding the request as one line at 20px/680, "Edit" on the right. Values not heard yet show as faint italic words ("blood group", "what kind") while LifeCall asks for them.

### Voice conversation
A well under the location card: an orb (Thinking Orbs, vendored in `web/src/vendor/thinking-orbs`) and one word for what LifeCall is doing (Connecting, Speaking, Thinking, Listening), the End button, and the last three lines. The orb is cyan while the conversation is live and faint grey when it ends; it does not glow, and it holds still under reduced motion. Its states: speaking is *working*, thinking is *reasoning*, listening is *idle*, connecting is *waiting*. The question heading is visually hidden while talking. The orb is used only here: never on tiles or the map, where the pins already show a live call.

### Navigation
- **Top bar:** glass, LifeCall droplet and name left with "calls by Gemini Live", the amber test-mode strip (status, not a control), Safeguards link right.

### Go here card
The final answer after a hold: green-edged glass spanning the bento, rank badge and "Go to [centre]" as display type, green "Kept aside for you" line with the call-back quote directly under it ("Checked against the call back"), address, Open in Maps (primary), simulated tag, what to bring with its quote (muted, no caption), transcripts, and the SMS preview collapsed.

### Map pins and legend
Grey 10px dots for licensed centres; 26px numbered circles for ranked or called ones, coloured by state, dashed outline when simulated, scaled 1.35x when their tile is focused. The legend is a small glass key (ranked, being called, has it, none, simulated). On phones it shows only over the bigger map, so the answer follows the map strip directly; the tiles carry the same numbers and colours.

### Safeguards dialog
Strong glass, max 1040px; amber hero for test mode, a grid of well cards for the rules, and a tabular audit log with green allowed and red refused.

## Do's and Don'ts

### Do:
- **Do** keep neon for status only: cyan calling, green confirmed, red none, amber test mode.
- **Do** use the near-white action fill with dark ink for every primary action, and the white focus ring.
- **Do** give every answer its quote directly under the headline, in the script font at reading size, with the "checked against the call" caption, once per card.
- **Do** mark everything simulated with the dashed outline or dashed tag.
- **Do** keep a tile's rank badge identical in number and state to its map pin, and link them on hover, focus and tap.
- **Do** keep the map tiles dimmed and the pins at full strength.
- **Do** put judge material in collapsed sections one tap away: "How LifeCall did this" (agent steps, first-answer time, ranked summary) and the transcripts.

### Don't:
- **Don't** put glow on anything that is not being called right now.
- **Don't** add eyebrows or kickers above headings.
- **Don't** repeat the held centre as a tile once it is kept aside; after a hold it lives only in the Go here card.
- **Don't** fill a resting button with cyan, green, red or amber; the only neon action state is the microphone turning red while it records.
- **Don't** show a fact without its quote, or hide the test-mode strip or a simulated tag.
- **Don't** stack glass on glass; separate content inside a panel with wells and hairlines.
- **Don't** restate the request, the reassurance or the proof caption on the same screen (Say-It-Once).
