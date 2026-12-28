"""AG07. Offline, evaluation-only fixture interpretation."""

PROTOCOL = "ag07/1.0"
SPECIALISTS = {
    "AG01": "FixtureTrick",
    "AG02": "TrickAndTreatRouter",
    "AG03": "ProposalTrick",
    "AG04": "EmailTreat",
    "AG05": "EmailTrick",
    "AG06": "RoleplayTrickAndTreat",
}
COHORTS = ("stable", "changed", "missing")
SPLITS = ("validation", "holdout")
