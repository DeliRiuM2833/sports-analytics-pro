"""Ataque, defensa y ritmo con contadores 5v5 de MoneyPuck."""

EXTRA_FIELDS = (
    "shotsOnGoalFor", "shotsOnGoalAgainst",
    "highDangerShotsFor", "highDangerShotsAgainst",
    "highDangerxGoalsFor", "highDangerxGoalsAgainst",
    "goalsFor", "goalsAgainst",
)

METRIC_GROUPS = {
    "advanced": [
        "xgf_per60", "xga_per60", "xgd_per60",
        "xgf_pct", "corsi_pct", "fenwick_pct",
    ],
    "offense": [
        "sog_for_per60", "attempts_for_per60",
        "xg_per_attempt_for", "hd_for_per60",
        "hd_xgf_per60", "gf_per60", "xgf_per60",
    ],
    "defense": [
        "sog_against_per60", "attempts_against_per60",
        "xga_per60", "hd_against_per60",
        "xg_per_attempt_against", "ga_per60",
    ],
    "pace": [
        "attempts_total_per60", "sog_total_per60",
        "xg_total_per60", "hd_total_per60",
    ],
}


def validate_team_counts(values):
    for suffix in ("For", "Against"):
        shots = values[f"shotsOnGoal{suffix}"]
        unblocked = values[f"unblockedShotAttempts{suffix}"]
        if (
            values[f"goals{suffix}"] > shots
            or shots > unblocked
            or values[f"highDangerShots{suffix}"] > unblocked
        ):
            raise ValueError(
                f"Contadores 5v5 incompatibles: {suffix}"
            )


def calculate_team_metrics(totals):
    seconds = totals["iceTime"]

    def per60(value):
        return (
            round(value * 3600 / seconds, 6)
            if seconds > 0 else None
        )

    def quality(xg, attempts):
        return (
            round(xg / attempts, 6)
            if attempts > 0 else None
        )

    return {
        "sog_for_per60": per60(totals["shotsOnGoalFor"]),
        "attempts_for_per60": per60(totals["shotAttemptsFor"]),
        "xg_per_attempt_for": quality(
            totals["xGoalsFor"], totals["shotAttemptsFor"]
        ),
        "hd_for_per60": per60(totals["highDangerShotsFor"]),
        "hd_xgf_per60": per60(totals["highDangerxGoalsFor"]),
        "gf_per60": per60(totals["goalsFor"]),
        "sog_against_per60": per60(totals["shotsOnGoalAgainst"]),
        "attempts_against_per60": per60(totals["shotAttemptsAgainst"]),
        "xg_per_attempt_against": quality(
            totals["xGoalsAgainst"], totals["shotAttemptsAgainst"]
        ),
        "hd_against_per60": per60(totals["highDangerShotsAgainst"]),
        "ga_per60": per60(totals["goalsAgainst"]),
        "attempts_total_per60": per60(
            totals["shotAttemptsFor"] + totals["shotAttemptsAgainst"]
        ),
        "sog_total_per60": per60(
            totals["shotsOnGoalFor"] + totals["shotsOnGoalAgainst"]
        ),
        "xg_total_per60": per60(
            totals["xGoalsFor"] + totals["xGoalsAgainst"]
        ),
        "hd_total_per60": per60(
            totals["highDangerShotsFor"] + totals["highDangerShotsAgainst"]
        ),
    }
