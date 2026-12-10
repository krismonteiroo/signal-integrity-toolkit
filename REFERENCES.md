# References

Every formula in this toolkit is standard. This file records where each one
comes from, so a reader can check the implementation against the literature
rather than against the author's assertion.

Citations are at book-and-chapter level. Page and equation numbers are not
given because they vary between editions and printings, and quoting one that
turns out to be wrong is worse than not quoting it at all. No text, figure or
table from any of these works is reproduced here.

## Primary sources

**D. M. Pozar, *Microwave Engineering*, 4th ed., Wiley, 2012.**
Chapter 4 (Microwave Network Analysis) for the definition of S-parameters, the
ABCD matrix of a uniform transmission line and its conversion to S-parameters,
the shunt-element two-port, the input impedance of an open-circuited stub, and
the definition of group delay. Chapter 8 (Power Dividers and Directional
Couplers) for even/odd-mode analysis of symmetric coupled lines.

Used by: `core/reference.py` (the line and stub models, the coupled-pair
superposition), `core/groupdelay.py`, `core/sparam.py`.

**E. Bogatin, *Signal and Power Integrity — Simplified*, 3rd ed., Prentice
Hall, 2018.**
For the signal-integrity framing of these quantities: what return and insertion
loss mean for an interconnect, the dB conventions used in practice, and the
behaviour of lossy transmission lines.

Used by: `core/sparam.py`, `core/reference.py`.

**S. H. Hall and H. L. Heck, *Advanced Signal Integrity for High-Speed Digital
Designs*, Wiley, 2009.**
Chapter 5 and following, for the conductor loss proportional to the square root
of frequency arising from the skin effect, the dielectric loss proportional to
frequency, and the relation α_d = β·tanδ / 2.

Used by: `core/reference.py` (`propagation_constant`).

**T. S. Bird, "Definition and Misuse of Return Loss", *IEEE Antennas and
Propagation Magazine*, vol. 51, no. 2, April 2009.**
The sign convention this toolkit uses: return loss is a loss, so it is positive
for a passive device, and the common habit of quoting it negative describes a
port that returns more power than reached it.

Used by: `core/sparam.py`, and the conventions block of every report.

**D. E. Bockelman and W. R. Eisenstadt, "Combined differential and common mode
scattering parameters: theory and simulation", *IEEE Transactions on Microwave
Theory and Techniques*, vol. 43, no. 7, July 1995.**
The mixed-mode formulation: the differential and common wave definitions, the
orthogonal transformation matrix, and the four-block structure of the result
with the output mode as the first subscript.

Used by: `core/mixedmode.py`.

**W. R. Eisenstadt, B. Stengel and B. M. Thompson, *Microwave Differential
Circuit Design Using Mixed-Mode S-Parameters*, Artech House, 2006.**
Book-length treatment of the same material, including the 2·Z₀ and Z₀/2
reference impedances of the differential and common-mode ports, and the reading
of Scd and Sdc as measures of asymmetry.

Used by: `core/mixedmode.py`.

**C. R. Paul, *Analysis of Multiconductor Transmission Lines*, 2nd ed., Wiley,
2007.**
For coupled-line behaviour generally, and for the dependence of far-end
crosstalk on the difference between even- and odd-mode phase velocities, which
is why the homogeneous-dielectric assumption in the shipped coupled pair
understates FEXT.

Used by: `core/reference.py` (`coupled_pair_network`, and its documented
assumptions).

**A. R. Djordjević, R. M. Biljić, V. D. Likar-Smiljanić and T. K. Sarkar,
"Wideband frequency-domain characterization of FR-4 and time-domain
causality", *IEEE Transactions on Electromagnetic Compatibility*, vol. 43,
no. 4, November 2001.**
The causal wideband dielectric model. It is *not* implemented here: it is cited
as the reason the shipped loss model, which uses a constant loss tangent and a
constant permittivity, is stated to be non-causal and unsuitable for validating
a time-domain transform.

Used by: the limitations in `core/reference.py` and `01_datasets.md`.

**IEEE Std 370-2020**, *IEEE Standard for Electrical Characterization of
Printed Circuit Board and Related Interconnects at Frequencies up to 50 GHz*.
The modern reference for S-parameter quality checks — passivity, reciprocity,
causality. Passivity and reciprocity are asserted on the synthetic datasets in
the test suite; a full quality-metric implementation along these lines is
listed as future work and is not claimed.

## Software

**scikit-rf** — M. Arsenovic et al., "scikit-rf: An Open Source Python Package
for Microwave Network Creation, Analysis, and Calibration", *IEEE Microwave
Magazine*, vol. 23, no. 1, 2022. <https://scikit-rf.org/>

Used for Touchstone parsing, network representation, interpolation, and as an
independent implementation to cross-check this toolkit's transmission-line
model, group delay, dB conversion and mixed-mode conversion against.

## Where each formula is implemented

| Formula | Module | Validated against |
|---|---|---|
| Line S-parameters from ABCD | `core/reference.py` | `skrf.media.DefinedGammaZ0`, to 1e-10 |
| Skin-effect and dielectric loss | `core/reference.py` | closed-form `-8.686·α·ℓ` |
| Open-stub shunt admittance | `core/reference.py` | null position `v_p/(4ℓ)` |
| Coupled pair by even/odd modes | `core/reference.py` | reciprocity, passivity, and the mode-difference identity |
| Magnitude in dB | `core/sparam.py` | `skrf.Network.s_db` |
| Return and insertion loss | `core/sparam.py` | the lossless identity `IL = -10log(1-\|S11\|²)` |
| Group delay | `core/groupdelay.py` | closed-form `ℓ/v_p`; `skrf.Network.group_delay` |
| Mixed-mode transform | `core/mixedmode.py` | analytic odd/even transmission; `skrf.Network.se2gmm` |
