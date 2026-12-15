# TDR mode — implementation plan

v0.3 · 2026-12-15 · status: **implemented through step 5 (GUI)**; CLI (step 6)
and draggable gate markers remain open

> v0.3: steps 1-5 shipped. Deviations from plan, each deliberate: the gate is
> set by numeric mm fields only (open question 4 resolved toward v1 fields,
> dragging deferred); the discontinuity-location reading lives as a caption on
> the TDR chart rather than as an Observation in the reading panel (the panel
> does not know εeff; the chart does); the ripple-consistency check is a test
> (`test_tdr_and_the_ripple_period_name_the_same_round_trip`) rather than a
> runtime cross-display.
>
> v0.2: Kris directed a fully customizable mode - selectable window families and connector de-embedding by time gating with markers moved **into** scope; open question 1 is thereby answered (expose the window from day one).

Time-domain reflectometry computed from the measured S-parameters: turn
S11(f) into Γ(t), read it as an impedance profile along the line, and say
*where* the discontinuities the frequency domain only hints at actually sit.
This was deliberately deferred from v1 ("TDR and impedance analysis are
deferred rather than shipped on unverified formulas" — LOG, 2026-12-10); this
plan is the verification path that makes it shippable.

## 1. What v1 of TDR is, and is not

**In:**

- Step-response TDR of any reflection parameter (S11, S22, Sdd11 for pairs).
- **Selectable window family**: rectangular (none), Hann, Hamming, Blackman,
  and Kaiser with an exposed β. One implementation surface
  (`window(kind, beta, n)`), every option tested against the staircase for
  its documented main-lobe/side-lobe trade, and the active window always
  named on the chart.
- **Connector de-embedding by time gating.** Two markers on the time/distance
  axis - draggable on the chart, mirrored by numeric fields - select the gate;
  the reflection outside (or inside) the gate is removed in the time domain
  and the gated response transformed back. Raw and gated are drawn together,
  never gated alone: a gate is an edit of the data and must stay visible as
  one. Gate edges get their own soft window (configurable roll-off) because a
  hard gate rings.
- The impedance profile `Z(t) = Z0 · (1 + Γstep(t)) / (1 − Γstep(t))`.
- A distance axis `d = t · c / (2·√εeff)` driven by the **same εeff field the
  geometry card already owns** — one assumption, entered once, used by both.
- The resolution and alias-free range printed **on the chart**, because a
  band-limited TDR silently smooths a 1 mm discontinuity into invisibility
  and the reader must know what the instrument cannot see.
- An interpretation entry: the location of the largest discontinuities, cross-
  checked against the ripple-period reading (`ripple_period_hz` already infers
  the round-trip time between two reflections — TDR must find the same two,
  which is a built-in consistency test that costs nothing).

**Out (v2 or never):**

- Peeling / layer-stripping impedance correction. The plain profile is biased
  behind the first discontinuity; v1 states that limitation instead of
  correcting it - gating removes a connector's *reflection*, it does not
  undo the masking it causes further down, and the plan says so on the chart.
- TDT (transmission) and eye-related time analyses.

## 2. The signal path

```
S11(f), uniform grid, f1..fN
  → DC point synthesis            (the hard part — §3)
  → window w(f)                   (selected family; Kaiser β≈6 the default)
  → zero-pad to M ≥ 8N            (interpolates the time curve, adds no info)
  → real IFFT → γ(t)              (impulse response)
  → cumulative sum → Γstep(t)     (step response)
  → Z(t), d(t)                    (impedance profile over distance)
```

Every stage is a pure function in `core/tdr.py`, so each is testable alone.

## 3. The three known traps, and the plan for each

**DC extrapolation.** The IFFT needs S11 from DC, and every real file starts
at f1 > 0 (ours at 50 MHz, measured ones often higher). The step response is
*dominated* by the DC value — it sets the final level the step settles to.
Plan: extrapolate Γ(0) as the real-valued limit of a low-order polynomial fit
on the lowest decade, constrained to |Γ(0)| ≤ 1; report the extrapolated value
and the fraction of the band it was fitted on. Refuse (with the reason) when
f1 is so high the fit is guesswork — threshold to be set against synthetic
data, not chosen aesthetically.

**Resolution and range are properties of the sweep, not of the algorithm.**
Two-way values, to be printed with every chart:

- spatial resolution ≈ `c / (2·BW·√εeff)` — for 20 GHz and εeff 4: ~3.7 mm.
  A discontinuity pair closer than that merges into one blob.
- alias-free range ≈ `c / (2·Δf·√εeff)` — for Δf 50 MHz and εeff 4: ~1.5 m.
  Anything longer folds back on top of the profile.

**Windowing trades ringing for blur.** No window: sinc ringing that reads as
phantom discontinuities. Heavy window: real discontinuities smeared. Kaiser
with configurable β, default chosen by looking at the synthetic staircase
(§4), and the window *named on the chart* — a TDR plot that does not say its
window is not reproducible.

Preconditions enforced, not assumed: uniform frequency grid (refuse
non-uniform with the existing error type), passivity warning passed through
(a non-passive file can produce |Γstep| > 1 and a negative impedance — show
the profile but flag it).

## 4. Verification before GUI — the same discipline as mixed-mode

1. **New synthetic dataset** `line_stepped_z.s2p`: 50 Ω → 75 Ω → 50 Ω
   sections of exactly known lengths, built by cascading ideal line ABCD
   matrices in `01__generate_datasets.py` (same generator, same documentation
   flow). Closed-form expectations: plateau impedances, step locations.
2. **Closed-form tests** (`tests/test_tdr.py`):
   - matched line → flat profile at Z0 within the ringing floor;
   - `line_mismatched_50mm` → its two known discontinuities at the distance
     its known length implies, and the round trip must equal `1/period` from
     `ripple_period_hz` — two independent code paths, one physical quantity;
   - the staircase → plateaus within a stated tolerance of 50/75/50 Ω;
   - resolution claim honoured: two steps closer than the resolution merge,
     two steps farther apart resolve.
3. **Cross-check against scikit-rf** (`Network.step_response` /
   time-domain utilities), tolerance documented — same pattern as the group
   delay cross-check. Differences traced, not averaged away.
4. **Gating verification**: extend the staircase generator with a
   connector-like discontinuity (a short capacitive section) at a known
   position before the line; gate it out; the plateau impedances must recover
   to within a stated tolerance, and the gate's own ringing must stay below a
   stated floor. Also the negative control: gating a region with nothing in
   it must change the profile by less than the noise floor.
5. Only then: GUI and CLI.

## 5. Surfaces

- **GUI:** a fourth chart kind on Analyze — "TDR (impedance)" — appearing only
  for files that pass the preconditions. X axis in mm using the geometry
  card's εeff; hover gives (distance, Z). A TDR settings row: window family
  dropdown, β field (Kaiser only), gate on/off, gate start/end (numeric fields
  mirrored by draggable chart markers), gate roll-off. Raw and gated traces
  overlaid. Resolution/range/window/gate as a caption under the chart. One
  new reading entry (discontinuity locations).
- **CLI:** `si-tool tdr FILE --eps-eff 4.0 [--param S11] [--beta 6]` writing
  the profile CSV and a PNG — same writers for browser and terminal, as with
  everything else.
- **Exports:** profile CSV (distance_mm, time_ps, gamma, Z_ohm) + PNG.

## 6. Order of work

| # | Deliverable | Gate to the next step |
|---|---|---|
| 1 | `core/tdr.py` + staircase dataset + closed-form tests | plateaus and positions within tolerance |
| 2 | scikit-rf cross-check tests | agreement documented, discrepancies explained |
| 3 | interpret entry + ripple-period consistency test | the two methods name the same round trip |
| 4 | time gating + connector dataset + gating tests | plateaus recover gated; negative control clean |
| 5 | GUI chart kind + settings row + markers + exports | browser journeys green, screenshot reviewed |
| 6 | CLI + README section + REFERENCES update | — |

References to be added to `REFERENCES.md` when work starts: Bogatin ch. 8
(TDR), Keysight AN 1287-12 (time-domain from VNA data, windowing and
aliasing), IEEE Std 370-2020 (quality metrics already cited; its time-domain
annex for the causality/passivity interaction).

## 7. Open questions for Kris

1. ~~Expose the window from day one?~~ **Answered (v0.2): yes - full
   customization was the direction given.** Default stays Kaiser β≈6 so the
   first render is sensible.
2. ~~Add a capacitive discontinuity?~~ **Answered by the gating requirement:**
   the connector-like discontinuity the gate is verified against doubles as
   the non-plateau signature.
3. CLI priority: ship with the GUI step, or after? (Gate markers are a GUI
   affordance; the CLI would take the gate as `--gate start:stop` in mm.)
4. Marker interaction: dragging on the chart needs a Plotly shape-drag
   round trip per move. If it feels laggy over the remote desktop, are the
   numeric fields alone acceptable for v1, with dragging in v2?
