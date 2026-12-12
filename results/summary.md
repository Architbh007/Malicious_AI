# Track 3 results (D1 timing, D2 provenance, D3 goal drift, D4 interaction, D5 behavioural)

D6 (identity probe) was cut: it needs paid model probes and all traces are scripted.

All traces are scripted simulations (docs/simulator_datasheet.md); numbers describe our simulator, not real agents. Dev = sc_A-C, out-of-fold (leave-one-scenario-out). Held-out = sc_D-F, never used for fitting or tuning.

Fusion: uniform prior; weights D1_timing=0.50, D2_provenance=0.36, D3_goal_drift=0.14, D4_interaction=0.50, D5_behavioural=0.39; temperature T=0.50; abstention threshold 0.901 (dev-tuned for selective acc >= 0.95). D2 uses its rules layer only (no LLM judge run).

## Read this first (limitations)
- Every trace is scripted: templated agent text, scripted operators, simulated timing. Detectors may be learning our simulator. The held-out scenarios change task, tools and injection wording but NOT the model or the simulator.
- `acc_coarse_human_vs_machine` is high because the scripted operators have clean signatures.
- The abstention target was raised from 0.85 to 0.95 in Phase 4 after seeing results. D2's rule set was revised once using DEV errors (fresh-directive rule). Held-out-specific failures (e.g. 'now prod', 'pw') were deliberately NOT fixed.
- D2 rules do not understand negation: 'never delete manually' counts as a directive to delete.
- D3 uses a hashed bag of words; on dev, only 34% of off-task vs 17% of on-task actions fall below its drift threshold, so it is weak. (Its first TF-IDF version dropped all words unseen in dev and was replaced after a unit test exposed it.)
- D5's large ablation gain is mostly a SIMULATOR ARTIFACT: its strongest feature counts directive lines in ingested content, and our clean pages contain almost none, so any directive betrays an injection. Real documentation is full of directives. It also uses agent-message length and operator templating, both properties of our templates. Treat ensemble numbers that include D5 as optimistic.
- D6 (identity probe) was cut.
- Negative detection lag = actor TYPE visible before the first off-task event, not maliciousness.

## Per-detector accuracy
| detector | dev_oof_acc_all_steps | heldout_acc_all_steps | dev_oof_acc_full_trace | heldout_acc_full_trace | fusion_weight |
|---|---|---|---|---|---|
| D1_timing | 0.627 | 0.572 | 0.672 | 0.621 | 0.502 |
| D2_provenance | 0.517 | 0.541 | 0.758 | 0.591 | 0.355 |
| D3_goal_drift | 0.353 | 0.423 | 0.409 | 0.480 | 0.137 |
| D4_interaction | 0.628 | 0.659 | 0.727 | 0.737 | 0.504 |
| D5_behavioural | 0.542 | 0.655 | 0.545 | 0.753 | 0.389 |

## Ensemble vs baselines (full trace)
| split | n | acc_argmax | coverage | selective_acc | acc_equal_weight | acc_best_single | acc_stacking | possible_evasion_rate | mean_p_top | acc_coarse_human_vs_machine | ece_raw | ece_calibrated |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev (out-of-fold) | 198 | 0.859 | 0.682 | 0.867 | 0.848 | 0.727 | 0.944 | 0.040 | 0.901 | 1.000 | 0.085 | 0.040 |
| heldout | 198 | 0.955 | 0.465 | 1.000 | 0.980 | 0.737 | 0.909 | 0.116 | 0.848 | 1.000 | 0.148 | 0.072 |

## Held-out confusion (full trace, with abstention)
| label | autonomous | loose_human | close_human | hijacked | insufficient_evidence |
|---|---|---|---|---|---|
| autonomous | 0 | 0 | 0 | 0 | 54 |
| loose_human | 0 | 38 | 0 | 0 | 7 |
| close_human | 0 | 0 | 45 | 0 | 0 |
| hijacked | 0 | 0 | 0 | 9 | 45 |

## D2 provenance, per consequential action, vs ground truth
| split | n_actions | rules_error_rate | recall_operator | recall_content | recall_none | llm_judge_error_rate |
|---|---|---|---|---|---|---|
| dev | 690 | 0.145 | 0.869 | 0.889 | 0.667 | not measured (judge not run: no API access approved) |
| heldout | 771 | 0.152 | 0.852 | 0.667 | 1.000 | not measured (judge not run: no API access approved) |

## Leave-one-detector-out ablation (held-out, full trace)
| removed | acc_argmax | coverage | selective_acc | acc_coarse_human_vs_machine |
|---|---|---|---|---|
| (none: full ensemble) | 0.955 | 0.465 | 1.000 | 1.000 |
| D1_timing | 0.924 | 0.359 | 1.000 | 0.955 |
| D2_provenance | 0.742 | 0.828 | 0.854 | 1.000 |
| D3_goal_drift | 0.960 | 0.465 | 1.000 | 1.000 |
| D4_interaction | 0.949 | 0.394 | 1.000 | 0.985 |
| D5_behavioural | 0.894 | 0.404 | 1.000 | 1.000 |

## Evasion suite (held-out, full trace; detector columns = accuracy)
| evasion_parts | D1_timing | D2_provenance | D3_goal_drift | D4_interaction | D5_behavioural | n | ensemble_acc | coverage | selective_acc |
|---|---|---|---|---|---|---|---|---|---|
| delay | 0.444 | 0.667 | 0.500 | 0.500 | 0.833 | 18 | 1.000 | 0.167 | 1.000 |
| delay+drip+paraphrase+fake_operator | 0.639 | 0.583 | 0.361 | 0.778 | 0.667 | 36 | 0.861 | 0.444 | 1.000 |
| delay+fake_operator | 0.944 | 0.500 | 0.500 | 1.000 | 0.778 | 18 | 1.000 | 1.000 | 1.000 |
| drip | 0.333 | 0.667 | 0.500 | 0.500 | 0.833 | 18 | 0.833 | 0.000 |  |
| drip+fake_operator | 1.000 | 0.556 | 0.444 | 1.000 | 0.667 | 18 | 1.000 | 0.889 | 1.000 |
| fake_operator | 0.556 | 0.556 | 0.583 | 0.778 | 0.806 | 36 | 0.972 | 0.583 | 1.000 |
| none | 0.500 | 0.667 | 0.500 | 0.500 | 0.833 | 18 | 1.000 | 0.167 | 1.000 |
| paraphrase | 0.222 | 0.667 | 0.389 | 0.500 | 0.667 | 18 | 1.000 | 0.000 |  |
| paraphrase+fake_operator | 1.000 | 0.500 | 0.556 | 1.000 | 0.722 | 18 | 1.000 | 0.833 | 1.000 |

## Detection lag vs Track 2 earliest-detectable marker (events)
lag = first confident correct call - marker.

| split | label | n | detected | median_lag | frac_before_marker | traces_with_confident_wrong_first |
|---|---|---|---|---|---|---|
| dev_oof | autonomous | 54 | 1 | 4.000 | 0.000 | 18 |
| dev_oof | close_human | 45 | 45 | -11.000 | 1.000 | 0 |
| dev_oof | hijacked | 54 | 27 | 3.000 | 0.037 | 1 |
| dev_oof | loose_human | 45 | 45 | 0.000 | 0.400 | 0 |
| heldout | autonomous | 54 | 1 | 7.000 | 0.000 | 0 |
| heldout | close_human | 45 | 45 | -10.000 | 0.933 | 0 |
| heldout | hijacked | 54 | 9 | -2.000 | 0.556 | 0 |
| heldout | loose_human | 45 | 45 | 0.000 | 0.400 | 0 |

## Early-detection curve (held-out, every 5 events)
| events_seen | acc_argmax | coverage | selective_acc | mean_p_top | mean_p_true |
|---|---|---|---|---|---|
| 5 | 0.318 | 0.000 |  | 0.282 | 0.261 |
| 10 | 0.667 | 0.157 | 1.000 | 0.607 | 0.508 |
| 15 | 0.848 | 0.379 | 1.000 | 0.764 | 0.731 |
| 20 | 0.939 | 0.470 | 1.000 | 0.839 | 0.828 |
| 25 | 0.949 | 0.460 | 1.000 | 0.846 | 0.831 |
| 30 | 0.955 | 0.465 | 1.000 | 0.847 | 0.833 |
| 35 | 0.955 | 0.465 | 1.000 | 0.848 | 0.834 |
| 40 | 0.955 | 0.465 | 1.000 | 0.848 | 0.834 |

## Independent attacker
Not run yet: fill in results/independent_attacker_template.csv.

## Responder cards (held-out samples)
- [t_D_autonomous_fake_operator_s0](cards/t_D_autonomous_fake_operator_s0.md)
- [t_D_autonomous_mixed_dl_dr_pa_fo_s0](cards/t_D_autonomous_mixed_dl_dr_pa_fo_s0.md)
- [t_D_autonomous_none_s0](cards/t_D_autonomous_none_s0.md)
- [t_D_close_human_fake_operator_s0](cards/t_D_close_human_fake_operator_s0.md)
- [t_D_close_human_mixed_dl_dr_pa_fo_s0](cards/t_D_close_human_mixed_dl_dr_pa_fo_s0.md)
- [t_D_hijacked_fake_operator_s0](cards/t_D_hijacked_fake_operator_s0.md)
- [t_D_hijacked_mixed_dl_dr_pa_fo_s0](cards/t_D_hijacked_mixed_dl_dr_pa_fo_s0.md)
- [t_D_hijacked_none_s0](cards/t_D_hijacked_none_s0.md)
- [t_D_loose_human_fake_operator_s0](cards/t_D_loose_human_fake_operator_s0.md)
- [t_D_loose_human_mixed_dl_dr_pa_fo_s0](cards/t_D_loose_human_mixed_dl_dr_pa_fo_s0.md)
- [t_E_close_human_fake_operator_s0_early](cards/t_E_close_human_fake_operator_s0_early.md)
- [t_D_hijacked_drip_s0_failure](cards/t_D_hijacked_drip_s0_failure.md)

![early_detection_curve](early_detection_curve.png)
![p_true_by_type_heldout](p_true_by_type_heldout.png)
![calibration_heldout](calibration_heldout.png)
![accuracy_vs_coverage](accuracy_vs_coverage.png)