# LifeCall: DEMO

The 1–2 minute video for the prototype submission (U6), and the run it is cut from. Updates the
plan in `docs/05_build_plan.md` §4 to what was built: 3 calls (not 6), one of them a **real phone
call** answered by the builder playing a blood bank ("Ring my phone"), on a Compute Engine VM.

## Rules for the video
- **1:45–2:00.** English subtitles for every Telugu or Hindi line.
- **Say what is simulated.** The two simulated blood banks keep their "Simulated" tags on screen.
  The phone call is the builder playing blood-bank staff: caption it so ("Real phone call · answered
  by the builder, playing a blood bank"). Never say or show that a real blood bank answered.
- **Waiting is cut, not hidden.** Jump-cut the waits; any sped-up stretch is captioned "2× speed".
- Claims match the README: Gemini Live on the calls, ADK coordinator, Gemini structured output for
  the verifier, Vertex AI, Firestore, Compute Engine. (Not Cloud Run; not Agent Engine.)

## Before recording (10 min)
1. **Site idle:** https://34-100-238-185.sslip.io/health shows `"runs":0`.
2. **Browser:** Chrome, a fresh window, 1440×900 (or full screen at 100% zoom), no other tabs or
   bookmarks bar. Allow the microphone and location for the site. Location should come out as
   Gachibowli (or type "Gachibowli" in the area box).
3. **Phone:** on loudspeaker, close to the laptop microphone, volume up, Do Not Disturb off for
   calls. Calls come from the Twilio number. Your number has **5 phone tests a day** (one used at
   about 15:55), so: one rehearsal, one take, one spare.
4. **Recorder:** OBS, or Windows Game Bar (Win+Alt+R), capturing the screen, the system audio
   (LifeCall's voice in the browser) and the microphone (you, and the phone on speaker).
5. **Quiet room**; notifications off on the laptop.
6. **Fresh pop-up:** open the site in a new window (the "Who answers" pop-up shows once per tab).

## The run (do it once as a rehearsal, then record)
What you do, what to say, and what should appear. About 5–6 minutes raw.

| # | You do | Say (example) | On screen |
|---|---|---|---|
| R1 | Open the site. In **Who answers**, pick **Ring my phone**, type your number, tap **Ring my phone** | – | Strip: "Judge test · your phone rings" |
| R2 | Tap **Talk to LifeCall** | (LifeCall greets you in English) | Orb turns cyan, "Listening" |
| R3 | Answer in Telugu | "నాకు O negative blood కావాలి, రెండు units, packed red cells." | LifeCall switches to Telugu; the request line fills: 2 units, O−, PRBC, near Gachibowli |
| R4 | Let it read back; say it's right | "అవును, correct." | Read-back in Telugu; **Confirm and call** in view |
| R5 | Tap **Confirm and call** | – | Agent steps: find centres, stock hints, rank; map pins; 3 call tiles start |
| R6 | **Your phone rings** (top-ranked centre). Answer on speaker, play the blood-bank staff in Telugu | "హలో, బ్లడ్ బ్యాంక్." → "ఉంది అండి, రెండు units ఉన్నాయి." → "డాక్టర్ requisition form, patient blood sample తీసుకురండి." | Your tile "Your phone (judge test)" with live transcript; 2 simulated tiles talking at the same time |
| R7 | Wait for results | – | Ranked answers; each fact with its quote, "Their words, checked against the call"; any "Not confirmed" |
| R8 | Open **How LifeCall did this** | – | Gemini · ADK steps, first-answer time, ranked summary |
| R9 | On your centre's tile, tap **Ask them to keep it aside**, leave the name and number empty, tap **Call them back** | – | "Calling … back to ask them to keep it aside…" (the button shows once all 3 calls have finished) |
| R10 | **Phone rings again** (the hold call). Agree | "సరే, రెండు గంటలు పక్కన పెడతాను." | **Go to …** card: "Kept aside for you: 2 units, until …", the proof quote, address, **Open in Maps**, what to bring, the SMS (preview, not sent) |
| R11 | Open **Safeguards** (top bar), scroll once, close | – | Who may be called, test mode, caps, audit log |

**Not yet tried live:** the hold call back to your own phone (R9–R10). The code path is the one
the builder's earlier hold tests used, with your number instead; the rehearsal is its first run.

If a step goes wrong, finish the run anyway and start a new request for the take; the rehearsal is
for finding the timing, not for the video.

## Shot list (the edit, 1:55)

| Time | Shot (from the run) | Caption / subtitle | Voice-over (English) |
|---|---|---|---|
| 0:00–0:12 | Black or a phone dial screen, then the LifeCall page | "Hyderabad, 2 am. The doctor writes: O negative, 2 units." | "In an emergency, a family that needs blood still phones one blood bank after another. The national stock portal is often hours out of date." |
| 0:12–0:30 | R2–R4: talking to LifeCall in Telugu; fields fill; read-back | Subtitles of both sides; "Gemini Live, in Telugu, Hindi or English" | "LifeCall takes the request by voice, in the person's language, and reads it back before anything happens." |
| 0:30–0:38 | R5: Confirm; agent steps; pins and 3 tiles | "ADK agent on Gemini: find licensed centres (e-RaktKosh), rank, call in parallel" | "An ADK agent finds licensed blood centres nearby and phones them all at once." |
| 0:38–1:05 | R6: the phone ringing and being answered on speaker; split with the 3 tiles' live transcripts (2× speed where waiting) | "Real phone call · answered by the builder, playing a blood bank" · "2 simulated blood banks (Gemini Live)" · subtitles | "Each call is Gemini Live on a real phone line, speaking the staff's language. Here I'm playing the blood bank on my own phone; two simulated blood banks answer alongside." |
| 1:05–1:22 | R7–R8: answers with quotes; one "Not confirmed"; How LifeCall did this | "Every fact quotes the call. Nothing unquoted is shown." | "When a call ends, Gemini reads the transcript, and code checks that every fact and number was really said. Anything else is marked not confirmed." |
| 1:22–1:42 | R9–R10: Keep it aside → phone rings → agree → Go to card, Maps, what to bring, SMS | "The call back: a hold, confirmed from their words" | "With one tap it calls back to ask them to keep the blood aside, then gives the family the address, a map and what to bring." |
| 1:42–1:55 | R11 Safeguards, then end card | End card: "LifeCall · Gemini Live · ADK · Vertex AI · Firestore · Compute Engine" · the URL · #BuildwithGemini | "It calls only licensed centres, says it's an AI, and never gives medical advice. Minutes instead of an hour of phone calls." |

Voice-over is about 230 words: read it calmly, or use the captions alone if time is short.

## Edit notes
- Cut the waits (agent steps, ringing, verification) with jump cuts; caption any speed-up "2×".
- Keep both sides' audio of the phone call audible for 8–10 seconds in shot 0:38–1:05; that is the
  proof it is a real call.
- Subtitles: English for every Telugu line, yours and LifeCall's (the transcripts on screen help).
- Export 1080p MP4; upload unlisted to YouTube (or Drive, as the form asks); check it plays signed out.
- File name: `LifeCall_demo_BuildwithGemini.mp4`.

## Not in the video (and why)
- **Real blood banks mode:** not run live yet. If it is run and works, a 5-second clip may replace
  part of 0:38–1:05, captioned "Real blood bank, called live with an AI's enquiry".
- **Cloud Run / Agent Engine:** not used; the README says why (one VM holds the long audio sessions).
