# LifeCall: Data Sources and Data Pipeline

_Status: v1, 4 Dec 2026. The facility data is **live from public sources, not a static file**. Probed by hand on 2 and 4 Dec 2026; the request formats below were captured from the live sites._

## 1. Sources at a glance
| # | Source | Owner | What we take | How we pull it | When | Cost |
|---|---|---|---|---|---|---|
| S1 | **e-RaktKosh blood centre directory** | MoHFW, built by C-DAC | Licensed blood centres: name, address, phone, email, category, type, e-RaktKosh hospital code | Public JSON endpoint behind the website (§2.1) | Daily job, plus a "refresh" button | Free |
| S2 | **e-RaktKosh stock** | MoHFW / C-DAC | Units available by blood group and component per centre, with the centre's own "last updated" time | Public JSON endpoint (§2.2) | **When each request is made**, cached for 10 min | Free |
| S3 | **Google Places API (New)** | Google | `place_id` and lat/lng (geocoding); current phone, opening hours, business status | Official REST API with an API key (§2.3) | Geocode: when a facility is new or changed, and every 25 days. Contact: when a call batch is built | Inside the free monthly caps (§2.3) |
| S4 | **Eka Care ABDM Connect**: blood bank search | Eka Care (backed by e-RaktKosh via UHI) | Same stock as S2, searchable by GPS + radius | Official REST API with a bearer token (§2.4) | Day-1 test. If it works, it becomes the main route for S2 | Sandbox free |
| S5 | **LifeCall's own calls** | Us | Confirmed availability, quotes, hold, documents, contact name | Our verifier | Every call | n/a |
| S6 | **Manual overrides** | Builder | Do-not-call entries, corrections, the demo personas | `data/overrides.yaml` in the repo | Edited by hand | n/a |

**Not used:**
- **Govt. Blood Bank Directory CSV** (AIKosh / data.gov.in). The record is dated 2017. Kept only as a last-resort fallback.
- **ABDM Health Facility Registry.** It needs registration and approval, so it's roadmap.
- **OpenStreetMap.** Coverage is too thin.
- **Telangana DCA.** No list is published; we add its licence cancellations to S6 by hand.
- **ICU beds.** No live public source exists. Stretch mode uses Places plus the National Hospital Directory, as in design §4.2.

**What each layer is used for:**
- S1 decides **who may be called**: it's the allow-list.
- S2/S4 decide **who to call first**: a hint shown with its age, never as an answer.
- S3 gives **where they are** and **how to reach them now**.
- S5 is **the answer**.

## 2. How each source is pulled

### 2.1 S1: e-RaktKosh directory
```
GET https://eraktkosh.mohfw.gov.in/BLDAHIMS/bloodbank/nearbyBB.cnt
    ?hmode=GETNEARBYBLOODBANK&stateCode=36&districtCode=<d>&lang=0&abfhttf=<token>
```
- **`abfhttf`:** the same parameters, as JSON (`[{"name":"stateCode","value":"36"},{"name":"districtCode","value":"902"},{"name":"lang","value":"0"}]`), base64-encoded, with each character written as `\uXXXX`. It's how the page encodes its parameters, not a login or captcha.
- **Districts (Telangana = 36):** 902 Hyderabad, 908 Rangareddy, 920 Medchal-Malkajgiri.
  - On 2 Dec the Hyderabad page listed 82 centres. A script on 4 Dec got 41 for Rangareddy.
- **Response:** `{"data": [[sno, name, address, phone, email, category, "-", links_html, type], …]}`.
  - `links_html` holds the **hospital code** (`hospitalCode=29001`). We parse it and use it as the facility key: `erk_29001`.
  - `type` is "Blood Bank" or "Blood Storage Unit".
- **Checked:** works from plain Python (`urllib`) with no cookies (4 Dec).

### 2.2 S2: e-RaktKosh stock
```
GET https://eraktkosh.mohfw.gov.in/BLDAHIMS/bloodbank/nearbyBB.cnt
    ?hmode=GETNEARBYSTOCKDETAILS&stateCode=36&districtCode=<d>&bloodGroup=<g>&bloodComponent=<c>&lang=0&abfhttf=<token>
```
- **Response:** `[[sno, "name<br/>address<br/>Phone: …", category, availability_html, "YYYY-MM-DD HH:MM:SS", type], …]`.
  - Example values of `availability_html`:
    - `Available, O-Ve:4`
    - `Packed Red Blood Cells Not Available …`
- **These rows don't include the hospital code.** We match them to S1 by normalised name (rapidfuzz `token_set_ratio ≥ 90`) plus address overlap. Unmatched rows are logged and skipped.
- **Freshness seen on 4 Dec:** 31+ Hyderabad centres had updated between 09:44 and 11:42 the same morning.
- **One search = 3 districts × 1–2 component codes = 3–6 requests.** These are cached for 10 minutes per `(district, group, component)`.

**Code maps** (from the site's own drop-downs):

| LifeCall | e-RaktKosh code(s) |
|---|---|
| A+ / A- / B+ / B- / O+ / O- / AB+ / AB- | 11 / 12 / 13 / 14 / 15 / 16 / 17 / 18 |
| Bombay Oh+ / Oh- | 22 / 23 |
| PRBC | **12** Packed Red Blood Cells **and 28** SAGM Packed RBC (query both and merge) |
| Whole blood | 11 |
| Platelets | 14 Single Donor Platelet, 23 Random Donor Platelets, 20 Platelet Concentrate |
| FFP / Plasma | 13 Fresh Frozen Plasma, 19 Plasma |
| Cryoprecipitate | 17 |

**Rules for using e-RaktKosh politely:**
- At most 1 request per second, and at most about 10 per search.
- The user agent names the project.
- The directory is fetched once a day, not on every request.
- All parsing lives in one adapter (`backend/sources/eraktkosh.py`), so a change to the site breaks only one file.
- If a fetch fails, we use **the last good copy in Firestore** and show its age.
- We email eraktkosh@cdac.in to ask about API access, and the README says how the data is used.

### 2.3 S3: Google Places API (New)
**Geocoding, once per facility:**
```
POST https://places.googleapis.com/v1/places:searchText
X-Goog-FieldMask: places.id,places.displayName,places.formattedAddress,places.location
{"textQuery": "<name>, <address>", "locationBias": {"circle": {"center": {"latitude": 17.385, "longitude": 78.4867}, "radius": 50000}}, "pageSize": 3, "regionCode": "IN"}
```
- Accept the top result if the name matches (`token_set_ratio ≥ 80`) and it falls in the right district. Otherwise set `geo_status = unmatched`, and the facility is left out of radius search until it is fixed in S6.
- **SKU:** Text Search Pro ($32 per 1,000; 5,000 free a month). About 150 facilities, so this is free.

**Contact refresh, when a call batch is built (6–12 facilities):**
```
GET https://places.googleapis.com/v1/places/<place_id>
X-Goog-FieldMask: nationalPhoneNumber,internationalPhoneNumber,currentOpeningHours,businessStatus
```
- **SKU:** Place Details Enterprise ($20 per 1,000; 1,000 free a month). This is free at demo volume.
- **Phone choice:**
  - The e-RaktKosh phone comes first, because the blood centre entered it itself and it's usually the centre's direct line.
  - The Places phone is the fallback, used when the e-RaktKosh phone is missing or junk (`-`, `1234567890`, wrong length; checked with `phonenumbers`).
  - A facility whose `businessStatus` is `CLOSED_PERMANENTLY` is dropped.
- **Terms:**
  - Keep `place_id` for as long as we like.
  - Keep lat/lng **for at most 30 days**, so we re-geocode at 25 days.
  - Phone, hours and Google's name/address are **never stored**; they're used for the call and discarded.
  - The name and address we store come from e-RaktKosh (government data).
- There's no `blood_bank` place type, which is why we geocode by name + address rather than searching by type.

### 2.4 S4: Eka Care ABDM Connect (Day-1 test)
```
POST https://api.dev.eka.care/abdm/uhi/v1/blood-bank/search
     {"search_type": "location", "blood_group": …, "blood_component": …, "location": {"lat": …, "long": …}, "radius": {"value": 5, "unit": "km"}}
GET  https://api.dev.eka.care/abdm/uhi/v1/blood-bank/search/{request_id}
```
- **Auth:** a bearer token from an API client created in `console.eka.care`. It's self-serve.
- **Adopt it if** the Day-1 test returns Hyderabad centres with a clear group/component quantity and an update time. It's documented and searches by GPS + radius.
- **Otherwise** S2 stays the stock source. Both sit behind one interface: `StockSource.search(lat, lng, radius_km, group, component) -> list[StockHint]`.

## 3. Pipeline
```
06:00 IST daily ── refresh_directory ── S1 × 3 districts ──► facilities (upsert by erk_<code>)
                        │ new/changed address or lat/lng older than 25 days
                        └── geocode_facilities ── S3 Text Search ──► place_id, lat, lng, geohash

Request confirmed ─► find_facilities(lat, lng, 5 km) ── Firestore facilities (active, geocoded, not do-not-call)
                 ─► fetch_stock_hints(group, component) ── S2 / S4 (10-min cache) ──► stock_snapshots
                 ─► rank_facilities ── distance + capability + 24x7 + portal hint (weighted by age) + our recent confirmations
                 ─► build_batch(6) ── S3 Place Details per facility ──► phone, open now (not stored)
                 ─► place_calls_batch ── can_dial() ── TEST MODE: route to DEMO_ROUTE_PHONE / simulated answerer
                 ─► verifier ──► availability (expires in 2–3 h) + facility notes (memory)
```

## 4. What is stored (Firestore)
- `facilities/{erk_<code>}`
  - **From e-RaktKosh:** `source: "eraktkosh"`, `erk_hospital_code`, `name`, `address`, `district_code`, `category`, `type`, `erk_phone`, `erk_email`, `phone_valid`
  - **From Google:** `place_id`, `lat`, `lng`, `geohash`, `latlng_fetched_at`, `geo_status`
  - **Directory tracking:** `first_seen`, `last_seen_in_directory`, `active`. A facility becomes inactive after it's missing from two daily refreshes.
  - **Ours:** `do_not_call`, `notes{language, extension_hint, no_answer_count}` (facility memory)
- `stock_snapshots/{district}_{group}_{component}_{fetched_at}`
  - `rows[{facility_id | null, name_raw, available, units, erk_last_updated}]`, `source: "eraktkosh" | "eka"`
  - Kept 7 days for the "portal said X, the call said Y" view.
- `availability`, `calls`, `requests`: our own data (see TECH_STACK.md §6).

## 5. How the console shows each source
- **Confirmed by call** (S5): the answer, with its quote.
- **Portal hint** (S2/S4): "e-RaktKosh: O-ve 4 units, updated 11:30". Shown in grey under the ranking reason and never as an answer.
  - When the two disagree, the console shows both. "Portal said 4, the blood bank said 0" is the problem LifeCall solves, and a strong demo moment.
- **Source line on each facility:** "Licensed centre listed on e-RaktKosh · location © Google".

## 6. Risks
| Risk | Mitigation |
|---|---|
| e-RaktKosh changes or blocks the endpoint | One adapter; use the last good copy from Firestore; S4 as an alternative route; contact C-DAC |
| Name matching between S1 and S2 misses rows | Log unmatched rows; fix them in S6; the S4 test may make matching unnecessary |
| Places geocodes to the wrong building | Name + district check; `unmatched` facilities are left out; fix by hand in S6 |
| Junk phone numbers in e-RaktKosh | Validate with `phonenumbers`; fall back to Places. In test mode no facility number is dialled anyway |

## 7. Open decisions
1. **Who answers the calls in test mode.** One phone can answer only one call at a time. Pending: the builder's phone for 1 call, plus Gemini Live personas seeded from each facility's live S2 stock, labelled "simulated answer".
2. Whether S4 replaces S2 for stock (Day-1 test).
3. Whether the e-RaktKosh map view exposes coordinates (it would make geocoding unnecessary). Check on Day 1.
