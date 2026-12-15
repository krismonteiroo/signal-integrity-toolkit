# TDR mode — implementation plan

v0.1 · 2026-12-15 · status: planned, not started

Time-domain reflectometry computed from the measured S-parameters: turn
S11(f) into Γ(t), read it as an impedance profile along the line, and say
*where* the discontinuities the frequency domain only hints at actually sit.
This was deliberately deferred from v1 ("TDR and impedance analysis are
deferred rather than shipped on unverified formulas" — LOG, 2026-12-10); this
plan is the verification path that makes it shippable.

## 1. What v1 of TDR is, and is not

**In:**

- Step-response TDR of any reflection parameter (S11, S22, Sdd11 for pairs).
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

- Time gating / de-embedding by gating. Changes the data; needs its own
  verification story.
- Peeling / layer-stripping impedance correction. The plain profile is biased
  behind the first discontinuity; v1 states that limitation instead of
  correcting it.
- TDT (transmission) and eye-related time analyses.

## 2. The signal path

```
S11(f), uniform grid, f1..fN
  → DC point synthesis            (the hard part — §3)
  → window w(f)                   (Kaiser, β configurable; default β≈6)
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
4. Only then: GUI and CLI.

## 5. Surfaces

- **GUI:** a fourth chart kind on Analyze — "TDR (impedance)" — appearing only
  for files that pass the preconditions. X axis in mm using the geometry
  card's εeff; hover gives (distance, Z). Resolution/range/window as a caption
  under the chart. One new reading entry (discontinuity locations).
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
| 4 | GUI chart kind + captions + exports | browser journeys green, screenshot reviewed |
| 5 | CLI + README section + REFERENCES update | — |

References to be added to `REFERENCES.md` when work starts: Bogatin ch. 8
(TDR), Keysight AN 1287-12 (time-domain from VNA data, windowing and
aliasing), IEEE Std 370-2020 (quality metrics already cited; its time-domain
annex for the causality/passivity interaction).

## 7. Open questions for Kris

1. Default β for the Kaiser window — pick from the staircase, or expose from
   day one? (Plan: pick by evidence, expose as advanced.)
2. Is the staircase dataset enough, or add a stub/via-like capacitive
   discontinuity to show a non-plateau signature?
3. CLI priority: ship with the GUI step (4), or after?
