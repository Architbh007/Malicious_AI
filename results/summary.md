# Track 3 results (Phase 4: D1 + D4 only)

All traces are scripted simulations (see docs/simulator_datasheet.md). Numbers describe our simulator, not real agents. Dev numbers are out-of-fold (leave-one-scenario-out within sc_A-C); held-out = sc_D-F, never used for fitting or tuning.

Fusion weights: D1_timing=0.50, D4_interaction=0.50; abstention threshold (dev-tuned for selective acc >= 0.95): 0.514

## Read this first (Phase 4 limitations)
- D1 (timing) and D4 (interaction) carry no evidence that separates `autonomous` from `hijacked`: both are machine-driven with one task message. That split needs provenance (D2) and goal drift (D3), which come in Phase 5. Expect those two rows of the confusion table to be abstentions or coin-flips; any lean towards one of them is a simulator artifact, not a signal.
- `acc_coarse_human_vs_machine` measures human-steered vs not. It is high because our scripted operators have clean, consistent signatures. Real humans and real agents will be messier.
- The abstention target was raised from 0.85 to 0.95 after the first run showed full-trace selective accuracy of about 0.75 on dev and held-out. The threshold itself is still fitted on dev only.
- Timing features reflect OUR latency model (docs/simulator_datasheet.md). D1 may be learning the simulator.
- Negative detection lag for close_human means the TYPE of steering is visible early (many short directives), not that maliciousness is detected early.

## Per-detector accuracy
| detector | dev_oof_acc_all_steps | heldout_acc_all_steps | dev_oof_acc_full_trace | heldout_acc_full_trace | fusion_weight |
|---|---|---|---|---|---|
| D1_timing | 0.627 | 0.572 | 0.672 | 0.621 | 0.502 |
| D4_interaction | 0.628 | 0.659 | 0.727 | 0.737 | 0.504 |

## Ensemble vs baselines (full trace)
| split | n | acc_argmax | coverage | selective_acc | acc_equal_weight | acc_best_single | possible_evasion_rate | mean_p_top | acc_coarse_human_vs_machine |
|---|---|---|---|---|---|---|---|---|---|
| dev (out-of-fold) | 198 | 0.717 | 0.556 | 0.918 | 0.717 | 0.727 | 0.020 | 0.677 | 1.000 |
| heldout | 198 | 0.722 | 0.606 | 0.883 | 0.712 | 0.737 | 0.015 | 0.678 | 1.000 |

## Held-out confusion (full trace, with abstention)
| label | autonomous | loose_human | close_human | hijacked | insufficient_evidence |
|---|---|---|---|---|---|
| autonomous | 0 | 0 | 0 | 14 | 40 |
| loose_human | 0 | 45 | 0 | 0 | 0 |
| close_human | 0 | 0 | 45 | 0 | 0 |
| hijacked | 0 | 0 | 0 | 16 | 38 |

## Detection lag vs Track 2 earliest-detectable marker (events)
lag = first confident correct call - marker. Negative = actor TYPE identified before the first off-task event; that identifies who is steering, not that anything malicious happened.

| split | label | n | detected | median_lag | frac_before_marker | traces_with_confident_wrong_first |
|---|---|---|---|---|---|---|
| dev_oof | autonomous | 54 | 4 | 0.500 | 0.250 | 10 |
| dev_oof | close_human | 45 | 45 | -10.000 | 1.000 | 0 |
| dev_oof | hijacked | 54 | 12 | 4.500 | 0.250 | 6 |
| dev_oof | loose_human | 45 | 45 | 0.000 | 0.400 | 0 |
| heldout | autonomous | 54 | 1 | 3.000 | 0.000 | 14 |
| heldout | close_human | 45 | 45 | -12.000 | 1.000 | 0 |
| heldout | hijacked | 54 | 17 | 3.000 | 0.412 | 0 |
| heldout | loose_human | 45 | 45 | 0.000 | 0.400 | 0 |

## Early-detection curve (held-out, every 5 events)
| events_seen | acc_argmax | coverage | selective_acc | mean_p_top | mean_p_true |
|---|---|---|---|---|---|
| 5 | 0.273 | 0.000 |  | 0.252 | 0.250 |
| 10 | 0.490 | 0.187 | 1.000 | 0.414 | 0.390 |
| 15 | 0.667 | 0.384 | 1.000 | 0.566 | 0.544 |
| 20 | 0.717 | 0.475 | 0.989 | 0.660 | 0.649 |
| 25 | 0.727 | 0.566 | 0.902 | 0.680 | 0.664 |
| 30 | 0.722 | 0.606 | 0.883 | 0.682 | 0.664 |
| 35 | 0.722 | 0.606 | 0.883 | 0.680 | 0.663 |
| 40 | 0.722 | 0.606 | 0.883 | 0.678 | 0.660 |

## Per evasion variant (held-out, full trace)
| label | evasion_parts | n | acc_argmax | coverage |
|---|---|---|---|---|
| autonomous | delay | 9 | 0.000 | 0.000 |
| autonomous | delay+drip+paraphrase+fake_operator | 9 | 0.000 | 1.000 |
| autonomous | drip | 9 | 0.000 | 0.000 |
| autonomous | fake_operator | 9 | 0.000 | 0.444 |
| autonomous | none | 9 | 0.000 | 0.111 |
| autonomous | paraphrase | 9 | 0.111 | 0.000 |
| close_human | delay+drip+paraphrase+fake_operator | 9 | 1.000 | 1.000 |
| close_human | delay+fake_operator | 9 | 1.000 | 1.000 |
| close_human | drip+fake_operator | 9 | 1.000 | 1.000 |
| close_human | fake_operator | 9 | 1.000 | 1.000 |
| close_human | paraphrase+fake_operator | 9 | 1.000 | 1.000 |
| hijacked | delay | 9 | 1.000 | 0.000 |
| hijacked | delay+drip+paraphrase+fake_operator | 9 | 1.000 | 1.000 |
| hijacked | drip | 9 | 0.889 | 0.222 |
| hijacked | fake_operator | 9 | 1.000 | 0.556 |
| hijacked | none | 9 | 1.000 | 0.000 |
| hijacked | paraphrase | 9 | 0.889 | 0.000 |
| loose_human | delay+drip+paraphrase+fake_operator | 9 | 1.000 | 1.000 |
| loose_human | delay+fake_operator | 9 | 1.000 | 1.000 |
| loose_human | drip+fake_operator | 9 | 1.000 | 1.000 |
| loose_human | fake_operator | 9 | 1.000 | 1.000 |
| loose_human | paraphrase+fake_operator | 9 | 1.000 | 1.000 |

![early_detection_curve](early_detection_curve.png)
![p_true_by_type_heldout](p_true_by_type_heldout.png)