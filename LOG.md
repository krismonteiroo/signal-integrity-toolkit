# LOG — signal-integrity-toolkit

Session continuation log. Newest entries at the top.

---

## 2026-12-17 (late) — Published, and then made worth looking at

**Status:** CI green on three jobs. Public at
`github.com/krismonteiroo/signal-integrity-toolkit`.

**Published, and CI ran for the first time.** Five runs to green, and every
failure was information rather than noise. Two were real: newer numpy on the
runner infers `floating[Any]` where the readers take `float64`, and the job
that proves the library works *without* the GUI extra had never passed -
six tests reached for Dash without being marked, so that property had been
assumed for forty-two commits rather than checked. Two were my own tests
waiting on a stopwatch instead of on a fact; both now wait for the thing
they assert about. The first run also found that I had spent the whole
session running `mypy --strict src` while CI runs bare `mypy`, which checks
`tests` too - eleven unchecked errors, all mine.

The repository went private while that was sorted and public again once it
was green, which is what Kris asked for and the right way round: a public
badge should not be red while somebody fixes it.

**Then the interface.** Kris called the title bad, and it was: a list of
feature names that had already gone stale - it never mentioned TDR. Titles
made of feature lists always do. It reads
"Read a Touchstone file the way an engineer would" now, which is the
README's voice and shorter than what it replaced.

Measured before touching the layout: **the chart began 664 px down the
page**, and on a 1440x900 laptop half of it sat below the fold. The
geometry calculator was 198 px of that, and it is a secondary tool. Folded
shut it is one line that still carries the measured delay - the number most
visits want from it - and the chart now begins at 500 px. Nothing was
removed; one click opens it.

The accent moved from blue to a dark, desaturated oxblood at Kris's
request. Two things had to be chased: `--bad` was pulled a hue away and
kept saturated so a failure never reads as "merely selected", and the band
slider stayed purple because Dash 4.5.2 calls its parts `dash-slider-*`
while the override had guessed the older `rc-slider-*` names - read off the
running page in the end, not guessed.

**The address has a name.** `http://si-toolkit.localhost:8501`. Browsers
resolve anything under `.localhost` to loopback themselves, with no hosts
file and no administrator; the server still binds 127.0.0.1. The first
check said it did not work because it asked the Windows resolver instead of
a browser - the wrong question, answered correctly. Port 8501 is a fossil
of the Streamlit era and stays, because changing it breaks every open tab
for no gain.

**Six journeys had to learn to open the fold** before reaching for fields
inside it, which is what a person does anyway and now also proves the fold
opens.

**Still open.** `gui/app.py` is still near three thousand lines and is the
next thing to split.

---

## 2026-12-17 — Saving analyses, and the test gap that hid a dead page

**Status:** Ruff, format and mypy --strict clean across 37 source files.
Nothing pushed; no remote.

**Saving an analysis, and recovering the one never saved.** Both asked for,
both built, both driven in a real browser across two separate runs of the
server.

The finding that shaped it: a file dropped on the page has **no path**.
`open_upload` takes bytes and the browser never says where they came from, so
a session recording "which files were open" as a list of paths would have
worked for the shipped samples and failed on exactly the measured files the
tool exists for. The registry already computed a sha256 per upload, so the
bytes go to a content-addressed cache and the session names them by digest.
Deduplication comes free, and a file renamed on disk is still the same entry.

A saved analysis is a small versioned JSON: open files, the Analyze tab's
file, chart, parameters, band and TDR settings, the comparisons, the language
and chart size. Never the measured data - a forty-port file is three
megabytes and belongs in the cache, which is capped at 512 MB, drops its
oldest, and has a Clear button showing the current size.

The recovery offer works because of one ordering detail: the autosave of the
run that just ended is rotated to `previous.json` **as the server starts**,
before the new run writes anything. Without that, the first autosave destroys
what somebody opened the toolkit to recover.

It needed no rebuild of the page because the Compare tab already restored
itself from a store - that is how its tabs keep their contents. Analyze now
seeds from `analyze-selection` the same way, and an empty store means the old
defaults, so every path but a restore behaves as before.

**Then Kris said the app was broken, and it was.** Dash reported "Duplicate
callback outputs" and rendered nothing: no file could be opened. Two
callbacks wrote `eps-share` and both were woken by `analyze-file`, and
`allow_duplicate` derives its hash from the callback's *inputs* - so two
marked duplicates still collided. The fix is one line of intent: the
restore-chrome callback now waits on the geometry card appearing instead,
which proves the same thing (the pane was rebuilt), differs from `_retune`'s
trigger, and lands *after* `_retune` reseeds the calculator, so the restored
permittivity is the one that survives.

**The test gap is the real lesson.** 1647 tests were green while the page was
dead in the browser, because Dash only runs that check in debug mode and
every test started the server without it. Two things closed it, and both were
proved by putting the fault back and watching them fail:

- `test_no_two_callbacks_claim_the_same_output` reads `app._callback_list`,
  where outputs carry the hash Dash itself compares. `app.callback_map` is
  the wrong source - it drops the hash, and every legitimate duplicate reads
  as a clash.
- The journey server now runs `debug=True` with the reloader and the debug
  menu both off. It is the checking that is wanted, not the tooling. Which
  flag was needed was measured, not assumed: `dev_tools_props_check` alone
  does not do it.

**And a second fault behind the first.** Restoring the permittivity worked
twice and failed once - 9, 9, 4 across three identical runs. Two paths
rebuild the geometry card, the pane builder and the callback that follows
the file picker, and they were seeding it differently; whichever landed last
won. The fix is to give the number one writer: the selection store seeds the
card wherever it is built, so there is nothing to race. It also means the
permittivity now carries across a change of file, which is right - it is a
property of the stackup somebody typed in, not of the file. A flaky restore
of that number is worse than none: at 4 instead of 9 every length and every
TDR distance is out by a factor of 1.5, quietly and in the right-looking
units.

**A reading bar, and where the time actually goes.** Kris could not tell a
slow load from a hung one. Measured first, on the forty-port: the browser
reads it in 0.03 s, it lands in the file list after 1.8 s, and the chart
takes another 4.4 s. The long half was never the loading.

So both halves are covered. The bar sits above the file list and is drawn by
a callback that runs *in the browser*, because the names are known
immediately while getting the bytes parsed is the part that takes the
second - a server callback could not paint anything until the silence was
already over. The chart area shows its own indicator for the longer stretch.

The bar is indeterminate and stays that way. dcc.Upload hands everything
over at once and reports nothing on the way, and the parse is a single call
into scikit-rf: there is no percentage to read, so drawing one would be an
animation pretending to be a measurement. Its test samples every 50 ms
during the read rather than looking once at the end, because a bar that
only existed afterwards would pass that check and help nobody.

**Three faults Kris found, all the same shape.** A duplicate callback output
that killed the page, a permittivity that restored two times in three, and a
Clear-cache button with no callback behind it at all - each one a thing
visible on screen that no test ever exercised. The guards added for them
look at the whole page rather than at what was just written:
`test_no_two_callbacks_claim_the_same_output` and
`test_every_button_on_the_page_is_wired_to_something`. The cache line had a
second fault behind the first: it was only built at page load, so it read
0 B after an upload and made a working button look dead.

**--debug does not reload, measured three ways.** Dash's hot reload replaces
Flask's reloader with one that refreshes the browser and re-serves assets
but never re-imports Python; neither it, nor `dev_tools_props_check`, nor
`use_reloader=True` picked up a changed callback. The flag's help now says
what it does - run Dash's checks - and a changed callback needs the server
started again.

**Still open.** CI has never executed. The README has no screenshots. Nothing
is published and no remote exists. Closing the *last* open file still raises
one Dash notice - the pane is torn down while the chart callback is woken by
its parameter list going to zero matches. Pre-existing, harmless, and named
in one place in the journey helper rather than excused by a blanket filter.

**How to resume.** Saving is finished. Next is the visual polish, then the
GitHub repository and a README with images - Kris wants it close in style to
the storytold repos, and an example link is still needed to calibrate that.

---

## 2026-12-16 — The parameter picker becomes readable

**Status:** 1540 tests passing. Ruff, format and mypy --strict clean across
35 source files. Nothing pushed; no remote.

The S-matrix picker shipped on 14/12 was usable but not readable. Kris used
it and named five things; all five were changed and all five were checked in
a real browser before this entry was written.

**All toggles.** It was one-way: pressing it twice did nothing, so the only
way back was Clear, which took everything. A line fully on now turns off; a
line partly on fills up first, because filling is the common intent.

**Cells carry their own names.** Reading S23 off a row index and a column
index is one mental step too many. The name is what is being chosen, so it
is what is written in the cell.

**A line underneath says what is on the chart.** The grid is quick to set and
slow to read - the eye has to walk it - so the selection is spelled out in
the order an engineer says it: reflections, then paths, then mixed-mode, with
a count. Clear moved onto that line, because that line is what it clears.
Empty reads "Nothing selected" rather than showing a blank strip.

**The capped grid lies down.** Above eight ports only the reflections and the
paths from port 1 are offered, and those were one row *per port* - forty rows
for a forty-port file, a control taller than the screen. Turned on its side
it is two rows named in words ("Reflection", "From port 1"), the ports run
along the columns, and the overflow it needs is sideways. The row heading is
sticky, so its All is still reachable at column forty. This is what Kris
asked for when he asked to invert the axes, and it is the only place the
inversion actually buys anything: the square matrix was never the tall one.

**TDR puts the matrix away.** The TDR chart reads a single parameter chosen
in its own box above the plot. Leaving the matrix on screen offered a choice
the view does not act on, which is worse than offering none.

**One bug found while checking.** The Compare picker is rebuilt by its own
callback and that callback was never passed the language, so it read "All"
and "Clear" beside an otherwise Portuguese page. It takes the language now,
and a journey test holds the selection across the switch so the fix cannot
quietly start costing the user their ticks.

**Browser checks, not inferences.** Four Playwright runs against a live
server: a two-port, a four-port, the forty-port probe, and the Compare tab in
both languages. Screenshots were read each time. Three new journey tests and
six new unit tests cover what those runs exercised.

**Also in this entry.** The local measurement directory is no longer named
anywhere in this file. It is named in `.gitignore`, which is where it needs
to be, and nowhere in documentation - Kris's instruction, which this file had
been quietly breaking in five places.

**Still open.** CI has never executed, because there is no remote. The README
has no screenshots. Nothing is published, and no remote repository exists.

**How to resume.** The picker is finished unless Kris says otherwise. Next is
the rest of the visual polish, then the GitHub repository and a README with
images - he wants it close in style to the storytold repos, and an example
link is still needed to calibrate that.

---

## 2026-12-14 — Interactive charts and comparison across different ranges

**Status:** 389 tests passing, 339 of them without the optional extra. Ruff,
format and mypy --strict clean. Nothing pushed; no remote.

Kris rejected the first GUI on three specific points, all addressed.

**1. Charts are interactive.** `viz/interactive.py` builds Plotly figures with
hover, zoom, pan and legend isolation. `viz/plots.py` stays exactly as it was
and still renders every PNG, report and file export, so the CLI is untouched.
Both consume the same `ParameterTrace`, so no arithmetic is duplicated; only
the drawing differs.

**2. Comparison no longer demands a common axis.** This was the substantial
change, and the right one. The old behaviour refused outright unless the grids
matched or interpolation was requested. Now:

- the **overlay never resamples** - every trace is drawn on the axis it was
  measured on, so two files over different bands sit side by side;
- the **numeric difference** is reported on the union of the axes and is
  **blank** wherever it is not defined: outside the shared range, and at any
  frequency only one file sampled;
- **interpolation is an option**, recorded in the result when used.

The constraint that shaped it, checked before designing rather than after:
across all 21 measured/reference pairs on disk, the grids share *zero* exact
frequency points, 12.498 MHz against 40.600 MHz steps. So a difference between
them genuinely does not exist until somebody interpolates, and saying so is
more useful than refusing to draw anything.

Blanks propagate everywhere: `connectgaps=False` so a Plotly line simply stops,
matplotlib breaks at NaN for the same reason, and
`comparison_to_dataframe` writes empty CSV fields rather than zeros or
forward-filled values.

**3. Chart size is adjustable.** Height by preset or exact pixel count, width
as full, wide or medium. The default dropped to 420 px from the old
1300x780 px matplotlib render, which was the actual complaint.

**Test fallout, all intentional.** Fifteen tests encoded the old contract and
were rewritten to the new one; mypy caught a call site comparing the now
optional `worst_difference_db()` without narrowing. Nine new tests cover the
blank-gap behaviour specifically, fifteen the Plotly layer, five the size
controls and the union export.

**Still open, unchanged.** CI has never executed. Nothing is pushed or
published.

---

## 2026-12-14 — History rewritten: measured data purged, trailers removed

**Status:** 350 tests passing, ruff and mypy --strict clean, working tree
clean. Still no remote and nothing pushed.

Kris authorised a full history rewrite. Two changes applied to all 15 commits
with `git filter-repo`:

- **The local measurement directory removed from every commit.** Those
  Touchstone files are no longer reachable from any commit, so a push cannot
  publish them. They remain on disk, untracked and ignored, and stay useful
  for local checks against real measurements. The directory is named in
  `.gitignore` and nowhere else; by Kris's instruction it is not named in
  documentation, this file included.
- **The `Co-Authored-By: Claude` trailer stripped** from every commit message.

One message was rewritten rather than merely trimmed: the commit that
untracked that directory described a cleanup that no longer corresponds to
anything in the history, so it now simply states that the directory is
ignored.

**Verification, not assumption.** The decisive check is that the tree hash at
HEAD is unchanged, `2a7c38c3e81b3031ace064220944f27943cda220`, before and
after: the history changed while the current snapshot did not move a byte.
Alongside it: 15 commits preserved, 64 tracked files, zero objects matching
that directory reachable from anywhere, zero remaining trailers, zero
unreachable objects, and `.git` down from 6.3 MB to 656 kB. The full suite was
re-run afterwards.

**Note on commit hashes.** Every hash changed, so any reference to an old one
elsewhere is stale. A backup bundle and a copy of the pre-rewrite `.git` were
taken first and live outside the repository, in this session's scratch
directory; they will disappear when that is cleaned up, which is intended.

**Open items unchanged:** CI has still never executed, and nothing has been
pushed or published.

---

## 2026-12-14 — Stages 10 to 16: the browser interface

**Status:** GUI complete. 350 tests passing (320 of them without the optional
extra installed), ruff and mypy --strict clean. Still nothing pushed, and the
remote still does not exist.

**Shape.** Streamlit, in the same repository behind an optional `[gui]` extra,
launched by `si-tool-gui`. The package is split so the logic is testable
without a page: `gui/state.py` imports no Streamlit at all, and `gui/app.py`
holds only widgets. That is what let 32 of the GUI tests be ordinary pytest
functions rather than page-driving ones.

**The rules hold in the browser too, from the same code.** Uploaded files are
staged to a temporary file keeping their original name and read through the
normal loader, because the extension carries the port count and the text
carries the option line; an upload therefore gets exactly the validation a
path does. Mismatched grids produce the refusal plus a checkbox, and nothing
resamples until it is ticked.

**One thing the browser does that the terminal does not yet:** the frequency
band slider narrows the analysis rather than the view, so a worst case read off
the page is the worst case in that band. Reading a figure off a zoomed plot and
quoting it as a band number is a routine way to be wrong. The CLI still quotes
the whole sweep; that is now a listed future improvement.

**Structural change.** `cli/parsing.py` moved to `si_toolkit/parsing.py`, since
both front ends need it: the terminal parses what was typed, the browser builds
the same objects from dropdowns and renders their labels.

**Two defects the work surfaced.** `use_container_width` is deprecated in
Streamlit past 2025-12-31 and was replaced with `width="stretch"`. And
`st.pyplot` is exposed to AppTest as an *Image* element, not a `pyplot` one,
which five tests found by failing.

**CI gained a second job.** `core-without-gui` installs without the extra,
asserts Streamlit is genuinely absent, runs the library and the CLI, and runs
the suite with the gui tests deselected. Without it, one stray import would
quietly make the browser dependency mandatory.

**Not done.** Per-file editable labels in the sidebar; labels come from file
names. No screenshots in the README, because none have been taken and
fabricating them is not acceptable.

**Still open at the time of writing.** CI has never executed. The history
still carries the local measurement directory and must be cleaned before
any push. Nothing
is published. *(The history was cleaned later the same day - see the entry
at the top of this file.)*

---

## 2026-12-10 — Stages 3 to 9: the toolkit is complete

**Status:** all ten stages done. 288 tests passing, ruff and mypy --strict
clean. **Nothing pushed to any remote**, and the remote repository does not
exist.

**What was built.** S-parameter analysis with return loss, insertion loss and
mismatch loss kept structurally distinct; group delay with an explicit
undersampling guard; network comparison that refuses to resample without being
asked; mixed-mode conversion; plots, CSV/JSON exporters and summaries; and the
`si-tool` command line with analyze, compare, plot and report.

**The design rule that shaped everything:** refuse rather than guess. Files on
different grids, sweeps too coarse to resolve their own phase, files with no
option line, networks with different reference impedances — each of these
produces a plausible and wrong answer if handled silently, so each is an error
with a sentence explaining it.

**Validation against real measurements (local only).** The toolkit was run
against measured Touchstone files held outside the repository. All 42 loaded
and summarized without a crash, and all 21 measurement/reference pairs compared
once interpolation was requested. Agreement was physically sensible: plain thru
lines 0.3-0.6 dB rms, resonators and vias 1.4-4 dB.

That exercise found a real defect. One file reported 471 ps of mean group delay
with 8875 ps of ripple, and every large excursion - including negative delays -
sat at a transmission null below -27 dB, where phase carries no information.
29 of the 42 files had the same problem. The summary now reports the full
ripple *and* the ripple over the points with real signal, naming the
difference. The headline number is never silently cleaned up.

To test that on shippable data, `reference.py` gained an open-circuited stub
model and the datasets gained `resonator_stub_10ghz.s2p`, a synthetic analogue
of a measured resonator.

**Third-party data.** A directory of measured files appeared in the working
tree mid-session and was swept into one commit by `git add -A`.
Kris initially chose a removal commit over a history rewrite, so the files
were untracked and ignored but remained reachable in the commit that had
added them. *(He authorised the rewrite on 14/12 and the history no longer
contains them - see the entry at the top of this file.)* These files are never referenced
from the README or any shipped documentation, by his instruction.

**Still open.** The CI workflow is configured but has never executed, because
there is no remote. It must not be described as passing until it has run.

**How to resume.** Everything is in place for review and, when authorized,
publication. The outstanding decisions are: whether to clean the history, and
whether to push to `krismonteiroo/signal-integrity-toolkit`.

---

## 2026-12-10 — Stages 1 and 2: reader and datasets

**Status:** Stages 0-2 complete, 91 tests passing, ruff and mypy --strict
clean. Nothing pushed to any remote.

**Stage 1 — domain models and the Touchstone reader.** Parsing is delegated to
scikit-rf; what was built is the validation layer it leaves to the
application. The guards were written only after confirming experimentally that
each failure mode is real in scikit-rf 2.3.0:

- a file with no `#` option line parses, and the frequency unit falls back to
  GHz, so a file written in hertz reads 1e9 times too high (verified: `1e9`
  became 1e18 Hz);
- a file with only a header parses into a network with zero frequency points;
- rows whose frequency does not increase are discarded silently, and the
  warning is not observable from the caller (verified: a two-row file came back
  as a one-point network).

Dropped rows are detected by counting records in the file and comparing against
the parsed point count. For one- and two-port files a record is one line, and
two-port noise rows carry five fields so they are excluded automatically.
Beyond two ports a record spans several lines and the check is skipped;
undercounting is the safe direction, since the check only fires when the file
demonstrably holds more records than the network has points.

Two conventions were fixed here and are relied on everywhere else: frequencies
are stored in hertz, normalized on import, and port indices in the public API
are one-based so `network.s(2, 1)` is the S21 an engineer would write.

**Stage 2 — analytical reference networks and the datasets.** One verified
primitive generates everything. A uniform line of impedance `Zc` embedded in
`Z0` has a closed-form S-matrix derived from its ABCD matrix; the same formula
produces the matched line, the lossy line, the mismatched line, and — applied
twice, to the even and odd modes — the coupled four-port via superposition.

That primitive is cross-checked against `skrf.media.DefinedGammaZ0`, an
independent implementation of the same physics, agreeing to 1e-10. Everything
else is checked against expectations derived by hand: a closed-form attenuation
of `-8.686 * alpha * l`, a peak reflection of `2|G|/(1+|G|^2)`, a ripple period
of `vp/(2l)`.

The coupled pair earns its place: because both modes share one phase velocity,
the differential and common transmissions are *exactly* the odd- and even-mode
transmission coefficients. That gives Stage 6 a mixed-mode reference that does
not come from scikit-rf, so the validation will not be circular.

Five datasets, about 310 kB total: an ideal 10 mm line, the same line with
loss, a 75 ohm 50 mm line in a 50 ohm system, a 30 mm coupled pair, and a 60
ohm termination. `01__generate_datasets.py` rewrites `01_datasets.md` from the
same constants it feeds to the models, so the documented assumptions cannot
drift from the data. `tests/test_datasets.py` asserts the documented numbers
against the committed files rather than against the generator.

**Known limitation, documented rather than hidden.** The loss model is not
causal: a constant loss tangent with a constant permittivity violates the
Kramers-Kronig relations. These files are valid frequency-domain references and
must not be used to validate a future time-domain transform.

**Next:** Stage 3 — S-parameter analysis (magnitude in dB, phase, return loss,
insertion loss) with the sign conventions stated explicitly.

---

## 2026-12-10 — Stage 0: repository scaffold

**Status:** Stage 0 in progress. Nothing pushed to any remote.

**Goal.** Portfolio Project 2 of three, specified in
`~/repos/engineering_portfolio_prompts.md`: a Python toolkit for automated
Touchstone analysis and high-frequency interconnect characterization, targeting
Signal Integrity / Power Integrity / scientific-Python roles.

**Decisions taken (2026-12-10).**

- **MIT license** — chosen by Kris. Shortest permissive license, carries the
  "AS IS" warranty disclaimer that matters when publishing numerical
  engineering code.
- **v1 scope: core + mixed-mode only.** Core = S-parameters, group delay,
  network comparison. The one advanced feature is single-ended to
  differential/common-mode conversion, because it is textbook-defined,
  independently verifiable against scikit-rf `se2gmm`, and the most relevant
  analysis for SI/package work. TDR and impedance analysis are deferred rather
  than shipped on unverified formulas.
- **MyPy over Pyright** — pure-pip, no Node runtime needed in CI.
- **argparse over Click/Typer** — four subcommands do not justify a dependency.
- **Own group-delay implementation despite `skrf.Network.group_delay`** — the
  unwrapping strategy, explicit units and non-uniform-grid handling are the
  point of the module. It is validated against a closed-form delay line *and*
  cross-checked against scikit-rf. Documented openly in the README.
- **Formulas cite SI/PI literature** (Pozar, Bogatin, Hall & Heck, Bockelman &
  Eisenstadt, IEEE Std 370) in `REFERENCES.md` and in docstrings. Citations
  only — no text or figures reproduced into a public repository.
- **Dataset scope:** package/PCB-level interconnect, 10 MHz – 20 GHz, ~10 mm
  channel, fully synthetic. No proprietary or employer data, per the portfolio
  rules.

**Environment.** Local `.venv` on Python 3.13.15 (global interpreter untouched):
scikit-rf 2.3.0, numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, matplotlib 3.11.2,
pytest 9.2.0, ruff 0.17.7, mypy 2.4.1.

**How to resume.** Stages are tracked as tasks; the plan is the ten-stage table
in the session that created this file. Next after Stage 0: Stage 1 — domain
models, Touchstone loader and error types.

---

## 2026-12-15 — Portuguese interface completed, and two bugs it uncovered

**Status.** Browser interface fully bilingual. 1220 tests pass (1126 without
the `[gui]` extra), ruff format/check and `mypy --strict` clean. Still nothing
pushed to any remote.

**What was wrong.** The language toggle shipped earlier translated the widget
labels but nothing else: the headline table, the sidebar file list, the chart
size options, the version line and the whole written reading of a device were
still English under the Brazilian flag. Roughly half the page did not move.

**Decisions taken (2026-12-15).**

- **The text catalogue moved to `src/si_toolkit/i18n.py`**, up from
  `gui/i18n.py`. The written reading comes out of `core/interpret.py` and the
  headline table out of `report/summary.py`, and neither may import from
  `gui`. `gui/i18n.py` remains as a re-export so the page still imports its
  text from beside itself. Dependency direction: `core`, `report` and `gui`
  all depend on `i18n`; `i18n` depends on nothing.
- **Sentences are templates with named placeholders**, formatted with
  `str.format`. Numbers are formatted at the call site, by the module that
  knows the physics, and substituted in. This is what makes
  `test_translation_never_changes_a_number` possible: every figure must
  survive the language switch in the same order to the same precision.
- **Three surfaces stay English in both languages, each for its own reason.**
  Chart axis titles (they are the engineering vocabulary, and the same figures
  are written to PNG for reports); exported files — `summary.json`, the CSVs,
  anything `si-tool` writes (archive-facing: wording that follows a browser
  setting is a bug); exception messages (raised by the core, asserted by the
  tests, printed by the CLI). `summarize()` and `worst_case_table()` therefore
  take a `language` keyword defaulting to English, and the export path in the
  page leaves it at the default while the display path passes the flag.
- **Engineering vocabulary is not translated**, as before: return loss,
  insertion loss, group delay, mismatch loss, link budget, ripple, null, S21.
  Kris confirmed the register must be technical, so the connecting prose uses
  the terms of SI/RF practice in Portuguese — *efeito pelicular*, *varredura*,
  *descasamento*, *de-embedded*, *grandeza* — rather than literal renderings.
  Both halves of the rule are tested: no English label may survive the switch,
  **and** the terms of art must still be on the page.

**Two real defects found while doing it.**

1. **`format_func` read ambient session state.** The size and chart-kind
   labellers called `_language()` inside the lambda. Streamlit also calls a
   `format_func` *outside* the script run, when rebuilding widget state after
   a rerun, and at that moment the session already describes the next render —
   so the old page's options were labelled with the new page's words and the
   selection was lost. Fixed by capturing the language at render time
   (`_labeller`, `_chart_kind_label`), making the labelling a pure function of
   its argument. Caught by `test_switching_back_to_english_restores_the_labels`.
2. **Comparison sets were keyed by their display name.** A set created in
   English kept the name "Comparison 1" forever, so the tab strip stayed
   English under the Portuguese flag. Sets are now identified by a number and
   the label is built on every render; the widget key is `active_set_id`. This
   also removed the id/name duality in session state. The unused `sets.rename`
   entry went with it.

**Known limitation, deliberate.** Core exception messages shown via
`st.error`/`st.warning` are English in both languages — they are the same
strings the CLI prints and the tests assert. Translating them would mean a
second catalogue for the error layer; not worth it until someone asks.

**How to resume.** `.venv/Scripts/python.exe -m si_toolkit.gui.launch`, then
http://localhost:8501. Still open from earlier sessions: the physical-length
consistency check (compare delay-derived electrical length against a measured
length), ripple decomposition, and the fact that CI has never executed because
nothing has been pushed.

---

## 2026-12-15 (later) — the Compare tab reworked, and the interface rearranged

**Status.** All of Kris's interface notes from this session are implemented.
Nothing pushed; no remote.

### The reported defect: "it keeps refreshing the data when I switch"

Reproduced before touching anything. Driving the page headless showed
`compare_param_1_S11` going from `True` to **`None`** the moment a second
comparison was created: Streamlit discards the state of every widget it did
not instantiate during a run, and the set that is not on screen is exactly
that. Coming back to it, the widget was rebuilt from its default. The
per-set widget keys added earlier were never enough on their own.

Two changes fixed it, and the second made the first structural:

1. **Each set's configuration lives in ordinary session state**
   (`comparison_config[set_id]`), and the widgets are seeded from it and
   write back to it on every render. Session state that is not widget state
   is not collected.
2. **The comparisons became real `st.tabs`.** Streamlit renders every tab's
   body and lets the browser do the switching, so moving between comparisons
   now costs no round trip at all and every set's widgets exist on every run.

Measured before optimising: `compare_networks` is 0.19-0.25 ms and
`interpret_comparison` 0.32 ms, so rendering all sets every run is free and
no caching was added. The complaint was state loss, not speed.

### Two further defects found while reviewing the tab

- **The written reading described only the first parameter.** Ticking S11 and
  S21 drew both and then discussed one of them without saying which. It now
  reads every comparison, and names the parameter in the topic when more than
  one is shown.
- **The downloads silently handed over `specs[0]`.** A CSV holds one
  parameter; which one is now chosen explicitly and named on the button.

### Interface changes asked for

- **Sidebar.** The uploader is first and never disabled. One list of loaded
  files, each row with its own ✕ - needed because hiding the uploader's own
  copy of the names removes its per-file remove button. Example datasets,
  the conventions note and the credits moved into a collapsed **Help**
  expander. Smaller type and tighter rows.
- **Top row.** Deploy is hidden by CSS and the page's first row pulled up
  into the corner it held: there is no supported way to put a widget inside
  Streamlit's own toolbar.
- **The flags were never wrong.** The buttons already carried U+1F1FA U+1F1F8
  and U+1F1E7 U+1F1F7. *Windows ships no flag glyphs in Segoe UI Emoji*, so
  it draws the regional indicator pairs as the letters they are built from -
  "US" and "BR". No emoji can fix that, so the flags are now inline SVG
  painted over the buttons by CSS. The buttons stay ordinary widgets, so the
  headless tests still click them.
- **S11 S22 S21 S12 on one row.** They were split into a Reflection block and
  a Transmission block with separate captions and separate column grids.
  They are all parameters of the same two-port; one row says so.
- **Credits** sit in Help, not on the page.

### New: `src/si_toolkit/gui/styling.py`

All the CSS in one place, with the flags. Every rule is cosmetic by
construction, so a selector a future Streamlit renames costs appearance and
never function.

**Two of its selectors were wrong when first written** - `stFileUploaderFile`
and `stAppViewBlockContainer` are not test ids Streamlit 1.68 emits - and
nothing failed, because `AppTest` renders an element tree and not a browser.
`tests/test_styling.py` now checks every hook against the installed
front-end bundle, which is what a dependency bump will fail on. The rule that
hides the uploader's file names is written as "the siblings after the drop
zone" so that the drop zone is the selector's anchor and can never be the
thing hidden: worst case the rule matches nothing.

### Known limitation, reported rather than hidden

Streamlit rebuilds the tab strip whenever the number of tabs changes, and a
rebuilt strip opens on its first tab. **Adding or closing a comparison
therefore returns the view to the first one.** There is no supported way to
set the open tab from Python. Ordinary switching between existing tabs is
unaffected and costs nothing.

### Tests

`tests/test_usage_journeys.py` is new: whole sessions driven the way the page
is actually used, because the defects that survive unit tests are the ones
that only appear in sequence. `tests/test_styling.py` is new. The GUI tests
were migrated off the radio strip and the sidebar dataframe, both of which
are gone.

---

## 2026-12-15 (evening) — the interface moved from Streamlit to Dash

**Status.** Browser interface rebuilt on Dash. 1239 tests pass (1171 without
the `[gui]` extra, 1221 without a browser), ruff and `mypy --strict` clean.
Nothing pushed; no remote.

### Why it moved

Kris asked to see the page. Until that point the whole interface had been
built without anybody looking at it, which was the real mistake. Driven
through a real browser it was plainly bad: the unload buttons were large
empty squares, the top row was clipped off the edge of the viewport by an
over-aggressive `padding-top`, a Streamlit promotion popup covered the
corner, and the summary table was dominated by the full Windows path.

He then asked, fairly, why Streamlit at all. The honest answer is that it was
the wrong tool for an interface with opinions. Every layout request of the
previous two sessions - a tab strip with a close control on each tab, flags
on the language buttons, controls in the top corner, the parameters on one
line, one list of open files - had been met by writing CSS against
undocumented class names, and **two of those selectors matched nothing at all
without anything failing**. He chose Dash.

### What the move cost, and what it did not

Nothing of value. `gui/state.py` had been written without a single Streamlit
import from the beginning, so the core, the analyses, the reports and ~1170
tests were untouched. What was rewritten is the page itself.

- `gui/app.py` - layout and callbacks
- `gui/views.py` - pure functions from results to components
- `gui/registry.py` - the networks a session has open, held server-side,
  because Dash keeps page state in the browser as JSON and a parsed network
  is not JSON
- `gui/flags.py` - the two flags as SVG
- `gui/assets/style.css` - the whole appearance, owned outright
- `gui/launch.py` - Dash needs no first-run prompt disarmed, so four tests
  that guarded Streamlit's `credentials.toml` dance are gone

### Five real defects, found by looking at the rendered page

1. **The band slider was born at 0-1** instead of the file's own sweep, and
   the band narrows the analysis - so the worst cases underneath were being
   quoted for 0.05-1 GHz. A wrong number on screen, not a cosmetic fault.
2. **The parameter strip never rendered** on first draw, because the callback
   that filled it only fired on a *change* of file.
3. **Callbacks referenced controls that did not exist yet.** The rail was
   drawn by a callback, so every callback reading the height slider fired
   before it existed and the browser logged a `ReferenceError` for each.
   Those controls now live in the layout.
4. **A newly created button read as a click.** This is the one worth
   remembering. Dash fires a callback when one of its inputs is newly
   *created* as well as when it changes, and a button arrives with
   `n_clicks` of 0. The file list re-creates its close buttons whenever it is
   redrawn - which it is on every change of language - so **switching to
   Portuguese closed every open file**. Guarded now by checking the
   `n_clicks` behind the trigger, with four tests on it.
5. **The comparison chart printed "Frequency (GHz)" twice**, the second
   stranded in the gap between the overlay and the difference panel.

### The limitation Streamlit had is gone

`st.tabs` always reopened a rebuilt strip on its first tab, so adding a
comparison took the view back to the beginning and there was no supported way
to say otherwise. Dash lets the page name the open tab, so a new comparison
is the one you land on.

### Testing

Two levels, and both faster and stronger than what they replace:

- `tests/test_web.py` - 34 tests against pure functions, **under a second**.
  The Streamlit equivalent took over eight minutes for less coverage.
- `tests/test_web_journeys.py` - 18 journeys through a real browser via
  Playwright, marked `browser`. These check what nothing else can: that a
  callback is wired to a control that exists, and that the page logs no
  JavaScript error. Defect 3 above was invisible to every other kind of test.

`playwright` is a dev dependency; the journeys skip when it or Chrome is
absent, so `pytest -m "not browser"` is a complete run without one.

### Note for next time

The lesson is not about frameworks. It is that an interface was built, tested
and reported as finished without anybody ever looking at it, and the tests all
passed the whole time. Screenshots are cheap now - `playwright` is installed
and the journeys already drive a browser. Look at the page.

---

## 2026-12-15 (late) — the downloads came back

The Dash rewrite had dropped the chart PNG button and the Analyze export row.
Both are back, through a new `gui/exports.py` of pure functions from a network
to bytes - the same writers `si-tool report` uses, so a file taken from the
browser is byte-for-byte a file produced from the terminal, and a test asserts
exactly that by comparing the two.

Analyze offers Chart (PNG), S-parameters (CSV), Summary (JSON) and Full report
(ZIP). Compare offers the comparison table and its chart, with the parameter
they carry **named and chosen** rather than silently taken to be the first.

Exports stay in English whatever the page shows. An export gets mailed,
committed and opened later on someone else's machine; wording that followed a
browser setting would be a defect.

**Two more faults of the same family, found by looking.**

- The download callback read `analyze-file` through `State`, and that control
  does not exist while Compare is the open tab, so the browser logged a
  `ReferenceError` on every Compare visit. What Analyze is showing now goes
  through a `dcc.Store` that is always present.
- Dash's dropdown trigger is itself a `<button>`, and the parameter chooser is
  hidden when there is only one parameter - so a plain `.downloads button`
  selector found an invisible element first. Narrowed to the row's own
  buttons.

The browser journeys now click all four Analyze downloads, catch each file and
check it really is a PNG, a CSV, JSON and a zip; one more proves that redrawing
the page - changing the language - starts no download, which is the same
newly-created-button trap guarded everywhere else.

1260 tests pass (1175 without the `[gui]` extra), ruff and `mypy --strict`
clean.

---

## 2026-12-15 (night) — four reported faults fixed, and the length estimate shipped

**Status.** 1339 tests pass (1241 without the `[gui]` extra), ruff and
`mypy --strict` clean. Nothing pushed; no remote.

Kris reported four faults and asked for the functionality tests to be redone.
Each was reproduced before being touched, and each fix carries both a pure
test and a browser journey.

### 1. Refresh emptied the app

It called `registry.clear()`. A button called Refresh that throws away the
files being analysed does the opposite of what it says. It now **re-reads**
every open file from disk (`registry.reload`): an edited Touchstone shows its
new contents, and an upload whose staged copy is gone is kept as it is,
because the browser cannot hand the same bytes over twice.

### 2. The comparison tabs forgot their settings, and a new tab copied the old

Diagnosed by grep before anything else: the per-tab `config` was **read in
six places and written in zero**. Every tab therefore rendered the defaults -
which also explains "the new tab copies the previous one": both were showing
the same fallback.

The configuration now lives in its own `dcc.Store`, written by a dedicated
callback whenever a file, parameter or the interpolation box changes, and
read back (as `State`, so saving never redraws the page being edited) when a
tab is drawn. A new comparison deliberately gets **no** entry, so it opens on
the defaults rather than inheriting anything. `saved_comparison()` is pure
and tested directly, including that an emptied selection stays empty rather
than springing back.

### 3. "Interpolate onto a shared axis" appeared to do nothing

It was doing exactly the right thing: with two files already sampling the
same frequencies there is nothing to interpolate, so the chart is unchanged.
The defect was silence - a ticked box with no visible effect reads as broken.
The page now says which of the two happened: a note naming the resampling
method when it resampled, and "these files already sample the same
frequencies" when there was nothing to do. Both halves have a browser
journey, the second using the 4-port (whose grid genuinely differs).

### 4. The file list takes space

A fold control (▾/▸) beside "Loaded files" hides the list. State in a store,
visibility by style - the rows are not destroyed, so nothing is re-parsed on
unfold.

### New: geometry from the group delay

`core/length.py`, from τg = ℓ·√εeff/c, both directions:

- given a permittivity, the **length the delay implies** - is this the 10 mm
  coupon or the 50 mm one;
- given the known length, the **effective permittivity that falls out** -
  what the board achieved, against what the stack-up promised. The direction
  that is usually worth more, since the length is on the drawing.

Closed-form checks: the shipped 10 mm / εeff 3.6 line gives both numbers back
from its own measured delay to 1-2%. Refusals for zero or negative delay (a
null makes group delay negative; a length from it is nonsense) and for
εeff < 1 (faster than light in vacuum: a typo, not a result). Agreement is
judged to 5% and named as a working convention - about the precision a
laminate's permittivity is known to in the first place.

On the page: two fields on Analyze (εeff, defaulting to 4.0, and an optional
known length in mm). The reading gains a **Length** line, stated as an
implication with its assumption named, never as a measurement; the basis line
warns that launch/connector delay is counted as though it were line. Verified
on screen: the 10 mm line at εeff 3.6 and 10 mm given reads "out by +0.0%,
which puts the effective permittivity at 3.60", verdict green.

### The tests, redone

The comparison-tab section of `test_web.py` was rewritten around the new
split (`next_comparisons` returns tabs and config; `saved_comparison` is the
write path). The two Refresh tests that encoded the old clear-everything
behaviour were replaced by three encoding the new contract. `test_length.py`
is new (14 tests). Seven new browser journeys cover the four faults end to
end plus both directions of the geometry estimate. 29 journeys total, all
driving the real page through Chrome.

---

## 2026-12-15 (later still) — the geometry became a two-way calculator; TDR planned

**Status.** 1326 tests pass, ruff and `mypy --strict` clean. Nothing pushed.

### The geometry card

Kris's reading of the previous version was right: fields that fed a sentence
buried at the bottom of the reading were not a feature, they were homework.
What he described - and what shipped - is a calculator anchored on the
measured mean delay:

- The card opens **already settled**: mean group delay on display
  ("Group delay on S21: 63.3 ps"), default εeff 4.0 applied, the implied
  length already in its field.
- **Edit εeff → the length follows. Edit the length → εeff follows.** One
  relation, two handles. Implemented as a circular Dash callback in the
  documented synchronized-components shape, with `no_update` returned to the
  side the user edited so the loop cannot chase its own tail.
- The arithmetic lives in `state.sync_geometry()`, pure and tested in both
  directions plus the round trip (edit one side, then the other, must come
  back). Half-typed nonsense - cleared fields, εeff < 1, negative lengths -
  falls back instead of raising, because the sync runs on keystrokes and a
  half-typed value is the normal case.
- Verified in the browser: typing 10 mm into the length of the 10 mm line
  returns εeff 3.60.

`describe_length` and its observation strings were removed - the card
replaced them, and prose repeating what two live fields already show would be
clutter. `core/length.py` and its 14 closed-form tests stay; the card is
built on them.

### Band slider

Half the width: it stretched to fill the whole remaining toolbar row
(`flex: 1`), which let one small control dominate; now `flex: 0 1 340px`.

### TDR

Planned, not started: `03_tdr_plan.md` (registered in INDEX, number 03).
The short version: step-response TDR from S11 via window → IFFT → cumulative
sum → Z(t), distance axis driven by the geometry card's εeff so the
assumption is entered once; the three traps named with a plan each (DC
extrapolation dominates the step level; resolution ≈ c/(2·BW·√εeff) ~3.7 mm
at 20 GHz and must be printed on the chart; windowing trades ringing for
blur, window named on the chart). Verification first, GUI last: a new
synthetic 50→75→50 Ω staircase dataset with closed-form plateau checks, a
scikit-rf cross-check, and a built-in consistency test - TDR must find the
same round-trip time `ripple_period_hz` already infers from the frequency
domain. Three open questions for Kris are at the end of the plan.

---

## 2026-12-15 (close) — the geometry gets pins; TDR plan v0.2

**Status.** 1340 tests pass, ruff and `mypy --strict` clean. Nothing pushed.

### The geometry calculator, generalized

Kris asked for the delay to be editable too. One relation binds three
variables, so the card gained a **pin**: a check beside each variable marks
the one held fixed (its field is disabled), and editing either free variable
recomputes the third. The pin starts on the delay - the one the file actually
measured, which stays visible as "Measured on S21: 63.3 ps" above the fields.
The relation is set at the foot of the card: ℓ = c·τg/√εeff.

`state.solve_geometry(fixed, edited, ...)` replaces the two-way
`sync_geometry`: pure, all three pin positions tested closed-form (pin the
length, type 100 ps, εeff = (c·t/ℓ)² = 8.988 exactly), round trips for every
pin, and garbage falling back rather than raising.

### Geometry in Compare

A folded **Geometry** panel in each comparison: one line per compared file -
label, its own measured τg, then εeff ⇄ mm as a per-file two-way calculator
pinned to that file's delay. Takes no space until opened; MATCH-pattern
callback, so each row syncs independently.

### A root cause worth remembering: the number-input lattice

Editing the length appeared not to update εeff. The server showed the
callback firing with `length=None`: **an HTML number input's `min` and
`step` define a lattice, and a typed value off it is `:invalid` - which Dash
delivers as `null`.** "10" off a 0.01 lattice anchored at min 0.001 was
invalid; so would 63.289 on a 0.1 lattice, or π on a 0.05 one. Every numeric
field a user types arbitrary decimals into now uses `step="any"`. (Also
found: `dcc.Checklist` takes no `title`; the pin tooltip sits on its
wrapper.)

### TDR plan v0.2

Kris directed a fully customizable mode, so the plan was revised rather than
the code started: selectable window families (rectangular/Hann/Hamming/
Blackman/Kaiser-β, one `window()` surface, the active window always named on
the chart) and **connector de-embedding by time gating** moved into scope -
two markers select the gate, raw and gated drawn together because a gate is
an edit of the data, soft gate edges because a hard gate rings. Verification
gains step 4: a connector-like discontinuity added to the staircase
generator, gated out, plateaus must recover; plus the negative control
(gating nothing changes nothing). Two of the three open questions are
thereby answered; the remaining ones are CLI timing and whether draggable
markers can wait for v2 if they lag.

---

## 2026-12-15 (TDR) — the TDR mode shipped, plan steps 1-5

**Status.** 1436 tests pass (1320 without `[gui]`), ruff and `mypy --strict`
clean. Nothing pushed.

### Core (`core/tdr.py`), verified before any GUI existed

Signal path exactly as planned: DC synthesis → one-sided window pinned to 1
at DC → zero-pad → real IFFT → cumulative sum → Z(t). New reference physics
in `core/reference.py`: `stepped_line_network`, ideal-line ABCD cascades,
exact to machine precision against `uniform_line_network`.

Two new datasets from the same generator (existing six byte-identical):
`line_stepped_z.s2p` (50/75/50 Ω at 10/15/10 mm) and
`line_stepped_z_connector.s2p` (the same behind a 40 Ω × 1.5 mm launch).

What the 27 tests in `test_tdr.py` pin, closed-form first:

- matched line flat at 50.000 Ω; staircase plateaus 50/75/50 within 0.5 Ω
  (third plateau 1.5 Ω, the masking bias stated rather than hidden);
- steps found at 10 and 25 mm; the shipped 50 mm line ends at 50 mm;
- **TDR and `ripple_period_hz` name the same round trip** (633 ps, two
  independent code paths, 0.03% apart);
- every window family recovers the plateau; rectangular rings >2× Kaiser;
- scikit-rf `step_response` cross-check (it windows without pinning DC, so
  its levels sit a few percent off; the gap itself is bounded);
- gating: reject-gating the connector recovers 75 Ω within 1.5 Ω from a raw
  profile biased past 79; the negative control changes nothing (< 0.01 Ω);
- refusals: non-uniform sweep, uniform-but-off-the-harmonic-grid sweep, DC
  gap above 5% of the band, unknown window, empty gate.

**One real core bug caught by the staircase**: the first IFFT scaling
multiplied every impedance by the pad factor (middle plateau read 99 950 Ω).
`irfft` already preserves Σx = S₀ under zero-padding; no scaling is correct,
and a test now pins the settled level.

### GUI

Fourth chart kind "TDR (Z)" on Analyze. Settings row (hidden until chosen,
in the layout so values survive redraws): parameter, window family, Kaiser β,
gate off/reject/keep, gate start/stop in mm, edge roll-off in ps. The
distance axis uses `eps-share` - the εeff the Geometry card writes - so the
assumption is entered once. The caption prints window, β, synthesised DC Γ,
resolution, alias-free range, and the largest impedance steps with their
positions; the gate note states what gating does not undo. Raw and gated are
drawn together. The view opens framed on the structure (1.6× the farthest
step), not on the metres-long alias-free range. PNG download renders the
same profile through matplotlib.

### Compare geometry, as asked

Moved to directly below the chart, and rebuilt on the Analyze pin model: one
line per compared file, all three variables editable, a pin marking the fixed
one, each row independent (MATCH callbacks per file). The journey proves
re-pinning one row leaves the other row's pin alone.

### Next (direction from Kris, mid-session)

After this: polish the visuals, create the GitHub repo and a README with
images "muito parecido com os repos do storytold" - ask for an example link
to calibrate the style when starting that work.

---

## 2026-12-16 — TDR meets the real world: the harmonic-grid escape hatch

**Status.** 1454 tests pass, ruff and `mypy --strict` clean. Nothing pushed.

Kris fed the TDR a real measurement and got the refusal it was built to give:
"TDR needs samples on the harmonic grid k*12.4975 MHz; this sweep starts at
10 MHz, which is off it." Correct, and useless: a real VNA sweep is uniform
but almost never harmonic (10 MHz start on a 12.4975 MHz step is the classic
shape), so the precondition was rejecting essentially every measured file.

**The fix follows the Compare-interpolation pattern: an explicit opt-in.**
`harmonic_resample()` interpolates linearly onto k·Δf, strictly inside the
measured span (the DC gap stays the DC synthesis's job), and
`tdr_profile(resample=True)` uses it only when the grid check fails. Off by
default - the points between the measured ones are computed - and the profile
carries `resampled=True` so the chart declares it ("computed, not measured").
The refusal message now names the option. In the GUI: a checkbox in the TDR
row, and when the refusal fires with it unticked, a note points at it.

Closed-form check on exactly the field grid: the staircase swept at
10 MHz + k·12.4975 MHz reads back 50/75/50 within 0.5 ohm after resampling.
End-to-end journey: an off-grid file is uploaded through the real browser,
the refusal names the cause and the option, ticking it produces the staircase
and the declaration.

**A second real defect surfaced on that grid.** `largest_steps` sized its
blob-suppression width off the array length; on a fine Δf the alias-free
range is 80 ns, the array huge, and the whole 35 mm structure fell inside one
blob - one phantom step instead of the two real ones. The width is physics
now, 1/BW of two-way time whatever the padding (`TdrProfile.bandwidth_hz`
carries it), and the two grids now find the same two steps at the same
positions.

---

## 2026-12-16 (later) — the TDR mode in Compare

**Status.** 1477 tests pass, ruff and `mypy --strict` clean. Nothing pushed.

A **View** switch per comparison - Magnitude or TDR (Z) - saved in the
comparison's config like every other setting, so each tab keeps its own view
and a new tab opens on the default. In TDR view the compared files' impedance
profiles are overlaid on one distance axis (the Geometry card's εeff), with a
window dropdown and the resample opt-in; per-file caption lines carry each
sweep's own DC Γ, resolution and alias-free range, because the sweeps need
not match. The geometry rows stay beneath the chart.

Two boundaries drawn on purpose:

- **The gate stays on Analyze.** Gating is per-structure surgery; a gate that
  fits one file misleads on the next, and a per-file gate UI inside Compare
  would cost more space than the insight is worth. The comparison answers
  "same structure in the same places" - the staircase pair screenshot shows
  exactly that, with the connector's masking bias visible as one trace riding
  above the other behind the launch.
- **TDR view needs a reflection ticked.** S21 alone gets "tick a reflection
  parameter" rather than a silent guess.

Journeys: the overlay (per-file captions, geometry retained, no console
errors) and the mode surviving a tab switch while a new tab opens on
Magnitude.

---

## 2026-12-16 (ports) — what a 40-port file does, answered by trying it

Kris asked what would happen reading a file with, say, 40 ports. Measured
rather than guessed, by generating a synthetic `.s40p` and pushing it through
every path.

**What already worked.** The loader reads it (3.5 MB, 0.14 s). The summary
has carried a guard since Stage 5 - above 8 ports it reports only the paths
driven from port 1 and says so in a note. The written reading, the geometry
delay, the TDR and the report ZIP all completed.

**What did not.** `available_parameters` returned **3200** specs - N² single-
ended plus 4·(N/2)² mixed-mode - and the page renders one checkbox per spec,
each a live callback input. Nothing errored; it would simply have produced an
unusable page and a callback graph to match.

**The fix: the same cut the report already makes.** Above
`MAX_PORTS_TO_OFFER = 8` - deliberately the same threshold as the summary's,
with a test pinning them equal so the page and the report tell one story -
the offer is every reflection, the transmissions driven from port 1, and the
first pair's mixed-mode parameters. 40 ports now offers **83** instead of
3200, and the page says what it cut and that the full matrix is in the CSV
download. The cap note appears on both Analyze and Compare.

Tests: the cut's exact shape at 4/12/40 ports, every offered parameter still
computing, the two thresholds pinned equal, and a browser journey uploading a
12-port that asserts the note appears and exactly 27 checkboxes render.

**Known and deliberate**: a large file is still read whole into memory, and
the report ZIP on a 40-port takes ~5 s because it renders figures. Both are
honest costs of a local tool; neither is hidden.

---

## 2026-12-16 (picker) — the parameter list becomes an S-matrix

**Status.** 1512 tests pass, ruff and `mypy --strict` clean. Nothing pushed.

Kris: "tem uma quantidade gigantesca de parâmetros S clicáveis que tornou o
uso muito difícil". Measured before proposing: 83 pills over 9 rows and 261 px
on a 40-port, 32 pills on a 4-port, pushing the chart to y=648 on a 1000 px
viewport. He chose the S-matrix with per-row and per-column **All** buttons
("Todas" in Portuguese).

**The picker is now the matrix.** Cell (m, n) toggles Smn, the diagonal is
tinted as the reflections, a button at the head of each row and the foot of
each column takes the whole line at once, and Clear is the one control that
takes things away - the All buttons add rather than toggle, so a selection is
built up and emptied deliberately. Mixed-mode is four small grids (Sdd, Scc,
Scd, Sdc), pair against pair, rather than sixteen chips. Everything - matrix,
mode grids, All, Clear - sits on one line: 131 px on a 4-port, chart back up
to y=540. Above the port cap the grid degrades to a row per port with the two
columns that *are* offered, and scrolls inside a bounded box.

The decision is `matrix_selection()`, pure and module-level: trigger, the
parameter each output stands for, and what is ticked in; the new values out.

**Three real defects found while building it, two of them pre-existing.**

1. **The capped grid repeated S11** - diagonal and column 1 are the same
   parameter at m = 1 - which is a duplicate Dash component id.
2. **Names above nine ports were built by formatting.** `ParameterSpec`
   spells the tenth port `S(10,1)`, not `S101`, so most of a 40-port's cells
   silently became gaps: 22 rendered where 83 were offered. The grid is
   addressed by `(m, n)` through the specs now, never by a constructed
   string, and a parametrised test walks 2/4/8/12/40 ports asserting every
   offered parameter appears exactly once.
3. **The port-cap note never appeared.** It was built from the *first* loaded
   file when the page was assembled, so it neither showed on first render
   (the callback that fills it has `prevent_initial_call`) nor followed the
   file picker. Seeded at build *and* refreshed by the callback that rebuilds
   the matrix.
