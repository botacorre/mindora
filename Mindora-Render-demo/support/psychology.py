from datetime import timedelta


# Suggestions link to the existing Mindora pages. They contain no free text.
SUPPORT_RESOURCES = {
    "recovery": ("psych_suggest_recovery", "Короткие практики восстановления", "recovery"),
    "workload": ("psych_suggest_workload", "Дневник рабочей нагрузки", "workload"),
    "burnout_evidence": ("psych_suggest_evidence", "Признаки выгорания и источники", "burnout_evidence"),
}


def demo_checkins(monday):
    return [
        {
            "week_start": monday - timedelta(weeks=offset),
            "mood": mood, "stress": stress, "exhaustion": exhaustion,
            "detachment": detachment, "efficacy": efficacy,
        }
        for offset, mood, stress, exhaustion, detachment, efficacy in (
            (1, 3, 4, 4, 3, 3),
            (2, 2, 4, 5, 4, None),
            (3, 4, 3, 3, 2, 4),
            (4, 4, None, 2, 2, 4),
        )
    ]
