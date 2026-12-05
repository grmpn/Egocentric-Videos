# Project status

- Current milestone: **3 — Retarget hands and trajectories in simulation**.
- Stage: **Implementing** — authorized HOT3D detection, tracking and SLAM masking study.
- Active plan: [Detection/tracking/SLAM study, approved revision 1](plans/detection-tracking-slam-study.md). User pre-approved plans in the objective. Earlier reconstruction-method comparison remains paused.
- Milestone deliverable: repeatable simulation demonstration, exported robot trajectories and limit-check evidence; not yet accepted.
- Completed outcome: [A1–A5 results](experiments/detection-tracking-slam-study.md): batch 64 + highest per side + no refinement selected. A5 mean wrist error 69.57→22.34 mm; full-process wall 152.79→126.35 s, thirty final trials verified.
- Current work: B1 has completed and audited the first 50/200 fresh DROID/Metric3D trials, with no failures. Fifteen clips remain in the active queue; low/high-motion camera reviews and native/A5 repeat checks pass.
- Blockers or decisions: no current source ambiguity. Other applications share the RTX 4090. Seven pre-existing staged paths remain preserved separately.
- Next action: finish all 200 SLAM trials, then compare SE(3)/Sim(3), motion groups, predicted/oracle masks and practical costs.
- Last verification: **2026-12-05 UTC** — first fifty B1 camera/time/scale/mask/metric/timing audits pass, with both alignments available; native repeat ATE changes ≤0.37 mm on five shared clips. All thirty A5 trials remain verified. [Evidence](experiments/detection-tracking-slam-study.md).
