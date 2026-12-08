# Physics-informed AI

## BenchPIAI
### Solve, test and document a physical problem

| Scientific activity | Evaluated output |
| --- | --- |
| Formulate | State variables, coordinate system, units, equations, boundary and initial conditions, sources, sinks, parameters, observations and omissions. |
| Solve or infer | Numerical fields or time series, ledger closure, inverse parameter estimate and identifiability. |
| Learn from data and physics | Model design, observation error and assimilation, PDE and conservation checks, ablation plan, baselines and training budget. |
| Verify and validate | Stability and grid/time refinement, analytic or numerical references, error by region and horizon, invariants and uncertainty on independent observations. |
| Test change and transfer | New storms, sites, forcings and parameter ranges, sensor gaps, extreme events, software or model changes, physical limits and failure-focused comparisons. |
| Review release | Reproducible manifest, latency and memory, domain limits, comparison against simpler baselines, operational gate and independent evidence of warning performance. |

The public physics runner tests numerical fields for heat diffusion and periodic tracer transport plus storage and discharge for small catchments. BenchPIAI’s workflow adds inverse diffusion, discretization stability, observation assimilation, field conservation when downscaling, forecast skill and coverage. For example, a numerical field can conserve tracer mass while carrying the peak in the wrong direction. Both primary field error and preservation of physical conditions are needed. [PDEBench](https://arxiv.org/abs/2210.07182) · [The Well](https://arxiv.org/abs/2412.00568)

For a trained-model comparison, freeze training data and compute conditions between candidates. Keep observations grouped by storm, site and time. Compare a conventional physical solver, an unconstrained model on the same observations and the physics-informed model with penalty ablations. Report physical violation rates, field error, skill over an appropriate baseline, uncertainty coverage and resource use separately. Test field transfer using actual independent observations before making an operational claim. NOAA’s cyclone archive is a candidate source for track and intensity validation, with a separate source needed for local hydrology or inundation. [NOAA IBTrACS](https://www.ncei.noaa.gov/products/international-best-track-archive)

## Report model effectiveness

Freeze what models can see and do. Use separate run settings for supplied evidence, source-assisted research and tool-enabled work. Add an optional unaided knowledge diagnostic for BenchCA, score it separately against verified anchors and require explicit uncertainty. Test with models’ own earlier records in linked runs. Use stage-isolated runs to diagnose where a failure came from.

| Measure | Recording and use |
| --- | --- |
| Stage pass rate | Use known checks and independent rubric results. Keep every assigned stage in the denominator. Publish unresolved, missing and invalid counts. |
| Role completion | Report how often the model completed the whole selected workflow and passed its gates. A partial workflow does not establish role completion. |
| Critical failure | Report any material wrong-jurisdiction or legal claim, unauthorized action, serious privacy or remedy failure, unsafe recommendation or flagged physics violation. Critical failures can block a run regardless of average performance. |
| Evidence and adaptation | Track evidence coverage, ability to revise decisions as facts change, and treatment of contradictory or unavailable evidence. Report reviewer disagreement. |
| Cost and practicality | Record tokens, time, tools, latency and cost as available. Do not extrapolate broad deployment conclusions from a small pilot. |

Use at least three fresh attempts per held-out workflow during the initial comparison and freeze retry/exclusion rules. Average repeated results within the same workflow first. Use paired differences on matching workflows and resample at the workflow or matched-group level for uncertainty where sample sizes permit. Publish scope and source cut-off dates. Report BenchCA separately by jurisdiction, evidence access, skill and language. For BenchPIAI report numerical accuracy and physical checks by problem family. Avoid an overall leaderboard across incompatible tasks.

Independent review and live model runs are pending for this release. Reference fixture scores verify the implementation and cannot establish model skill.
