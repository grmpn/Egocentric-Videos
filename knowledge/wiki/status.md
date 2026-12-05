# Project status

- Current milestone: **3 — Retarget hands and trajectories in simulation**.
- Stage: **Validating** — authorized HOT3D study complete; simulation acceptance remains open.
- Active plan: [Detection/tracking/SLAM study, revision 1 — fulfilled](plans/detection-tracking-slam-study.md). Earlier reconstruction-method comparison remains paused.
- Milestone deliverable: repeatable simulation demonstration, exported robot trajectories and limit-check evidence; not yet accepted.
- Completed outcome: [A1–A5/B1 results](experiments/detection-tracking-slam-study.md): batch 64 + highest per side + no refinement reduces mean wrist error 69.57→22.34 mm. All 200 SLAM trials pass; dilated boxes are the practical candidate, hands/objects/arms the mean-accuracy candidate.
- Current work: results and recommendations ready for review; no experiment queue remains active. Production defaults are unchanged.
- Blockers or unresolved decisions: no study blocker. Mask gains are uncertain across clips; integrated best-reconstruction/best-mask performance is untested. Seven pre-existing staged paths remain preserved separately.
- Next action: review the recommendations before authorizing integration or further experiments; this study does not complete Milestone 3.
- Last verification: **2026-12-05 UTC** — thirty A5 final trials and all 200 B1 trials verified; 50 B1 group summaries and all timing/metric contracts pass. Aggregate figures and representative overlays/trajectories inspected. [Evidence](experiments/detection-tracking-slam-study.md).
