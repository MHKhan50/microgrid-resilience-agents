# Research protocol

## Research question
Can a transparent multi-agent decision-support workflow improve traceability, constraint compliance, and equity review for synthetic community-microgrid dispatch proposals compared with a single-pass heuristic baseline?

## Agent roles
1. TelemetryAgent validates input ranges.
2. ForecastAgent derives net demand and available battery energy.
3. CriticalityAgent ranks sites using an explicit weighted score.
4. DispatchAgent allocates a constrained generation budget while retaining reserve.
5. EquityAgent flags critical unserved sites and invalid household counts.
6. SafetyAuditAgent blocks invalid proposals and requires human approval.

## Suggested experiments
- Compare agent pipeline against FIFO and demand-proportional baselines.
- Ablate EquityAgent and SafetyAuditAgent; measure missed critical-site flags and unsafe proposals.
- Perturb telemetry (missing values, negative demand, invalid state of charge).
- Vary generation, reserve margin, and demand to measure unserved load and reserve violations.
- Report per-site outcomes, not only aggregate served energy.

## Metrics
Budget violation rate; reserve violation rate; critical-load unserved kWh; total unserved kWh; allocation disparity per household where applicable; invalid-input detection; abstention/block rate; trace completeness; human-review rate.

## Reproducibility
All bundled records are synthetic and deterministic. Record scenario IDs, software version, configuration, and random seeds for any future stochastic extensions. Do not describe synthetic cases as real grid telemetry or claim field validation.

## Safety boundary
This project is a research prototype. It is not connected to SCADA, DERMS, inverters, batteries, or utility control systems. It must not issue real dispatch commands. Any future real-world work requires qualified power-systems engineering, cybersecurity review, operator oversight, and applicable regulatory approvals.
