# Project status

- Current milestone: **3 — Retarget hands and trajectories in simulation**.
- Stage: **Implementing** — approved TACO ground-truth benchmark; broader simulation acceptance remains open.
- Active plan: [TACO hand-trajectory benchmark, approved revision 1](plans/taco-hand-trajectory-benchmark.md). Prior iPhone comparison and export plans remain fulfilled.
- Milestone deliverable: repeatable simulation demonstration, exported robot trajectories and limit-check evidence; not yet accepted.
- Completed outcome: all five **150-frame** HaWoR and HandFlow trials, individual/average metrics, component timing, memory, overlays and wrist plots verified. [Two-method results](experiments/taco-hand-trajectory-benchmark.md). Original three-method acceptance remains open.
- Current work: requested HaWoR/HandFlow comparison and StableHand recreation assessment are complete; no experimental StableHand implementation has begun.
- Blockers or decisions: StableHand is unrun (0/5): exact feature/depth exporters, GT-free camera/shape handling and authorized VGGT checkpoint access remain unresolved. [Feasibility assessment](experiments/taco-benchmark-preflight.md#stablehand-recreation-feasibility--2026-11-24). A reconstructed variant needs scope review.
- Next action: obtain the StableHand exporter specification/checkpoint access; if reconstruction is chosen, review a bounded cache-parity pilot before implementation.
- Last verification: **2026-11-24** — 40 focused tests pass; all ten exports and representative overlays/plot checked. Initial wrist error: HaWoR 64.22 mm, HandFlow 56.33 mm; end-to-end 0.56/0.84 FPS, both 100% final coverage. One-second camera RPE is 37.36/7.77 mm; short clips and 25–71 mm GT motion limit conclusions. [Evidence](experiments/taco-hand-trajectory-benchmark.md#verification-and-preserved-evidence).
