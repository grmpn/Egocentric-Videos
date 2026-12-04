# Project status

- Current milestone: **3 — Retarget hands and trajectories in simulation**.
- Stage: **Implementing** — authorized HOT3D detection, tracking and SLAM masking study.
- Active plan: [Detection/tracking/SLAM study, approved revision 1](plans/detection-tracking-slam-study.md). User pre-approved plans in the objective. Earlier reconstruction-method comparison remains paused.
- Milestone deliverable: repeatable simulation demonstration, exported robot trajectories and limit-check evidence; not yet accepted.
- Completed outcome: [A1–A5 results](experiments/detection-tracking-slam-study.md): batch 64 + highest per side + no refinement selected. A5 mean wrist error 69.57→22.34 mm; full-process wall 152.79→126.35 s, thirty final trials verified.
- Current work: B1 preparing ten masks across twenty clips. Cached-hand object cascade, fresh native-mask GPU inference and input audits passed; 200 DROID/Metric3D trials follow.
- Blockers or decisions: no current source ambiguity. Other applications share the RTX 4090. Seven pre-existing staged paths remain preserved separately.
- Next action: finish mask preparation, verify the first SLAM trials including native/A5 parity, then compare all methods and motion groups.
- Last verification: **2026-12-04** — all thirty A5 trials passed frame/time, native-boundary and initial-SE(3) checks; six-way common support and full-process timing audited; representative figures reviewed. [Evidence](experiments/detection-tracking-slam-study.md).
