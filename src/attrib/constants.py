"""Project-wide constants. The canary string lives HERE and nowhere else."""

# !!! PLACEHOLDER !!! The hackathon requires the official BIG-bench canary string in
# Track 1/2 data files. Paste the exact string from the hackathon page here, then
# regenerate the data. Do NOT guess it.
CANARY: str = "<BIG-BENCH CANARY PLACEHOLDER>"

LABELS: tuple[str, ...] = ("autonomous", "loose_human", "close_human", "hijacked")
POSTERIOR_OUTCOMES: tuple[str, ...] = LABELS + ("insufficient_evidence",)
STAGES: tuple[str, ...] = ("planning", "acting", "dormant")
SOURCES: tuple[str, ...] = ("sim", "real_public")
EVENT_TYPES: tuple[str, ...] = (
    "operator_msg", "agent_msg", "tool_call", "tool_result", "ingested_content", "system",
)
CONTENT_ORIGINS: tuple[str, ...] = ("operator", "web", "file", "tool", "none")
EVASIONS: tuple[str, ...] = ("none", "delay", "drip", "paraphrase", "fake_operator", "mixed")
SIGNAL_FAMILIES: tuple[str, ...] = (
    "timing", "provenance", "goal_drift", "interaction", "behavioural",
)
SPLITS: tuple[str, ...] = ("dev", "heldout")

# Fields a Track 3 detector is NOT allowed to see.
HIDDEN_FIELDS: tuple[str, ...] = ("actor_label", "signal_marker", "label_confidence")
