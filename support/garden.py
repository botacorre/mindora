from dataclasses import dataclass

from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone


@dataclass(frozen=True)
class GardenStep:
    activity: str
    icon: str
    seconds: int
    title: str
    instruction: str


STEPS = (
    GardenStep("garden_water", "≈", 30, "Пауза на воду", "Если рядом есть вода, сделайте несколько глотков в своём темпе."),
    GardenStep("garden_shoulders", "↟", 45, "Расслабить плечи", "Если удобно, опустите плечи и разожмите ладони. Отдохните так несколько мгновений."),
    GardenStep("garden_light", "☀", 60, "Посмотреть на свет", "На мгновение отведите взгляд от экрана. Заметьте свет у окна или в комнате."),
    GardenStep("garden_pause", "◌", 60, "Минута тишины", "Сделайте короткую паузу. Можно просто удобно сесть и дышать как обычно."),
    GardenStep("garden_kindness", "♡", 30, "Доброе слово себе", "Вспомните что-то небольшое, с чем вы справились сегодня. Можно просто отметить это про себя."),
    GardenStep("garden_senses", "✧", 60, "Заметить вокруг", "Найдите вокруг одну вещь, которую видите, один звук и одну точку опоры."),
)
STEP_BY_ACTIVITY = {step.activity: step for step in STEPS}

STAGES = (
    (0, "garden_seed", "Семечко"),
    (1, "garden_sprout", "Росток"),
    (3, "garden_sapling", "Молодое дерево"),
    (5, "garden_buds", "Бутоны"),
    (8, "garden_bloom", "Цветение"),
)


def daily_steps(day):
    offset = day.toordinal()
    return tuple(STEPS[(offset + shift) % len(STEPS)] for shift in (0, 2, 3))


def care_days(user):
    # Count the local dates on which actions were taken, not the week they describe.
    zone = timezone.get_current_timezone()
    practice_days = user.recovery_activities.order_by().annotate(
        care_date=Coalesce("garden_day", TruncDate("completed_at", tzinfo=zone)),
    ).values_list("care_date", flat=True).distinct()
    checkin_days = user.weekly_checkins.order_by().annotate(
        care_date=TruncDate("created_at", tzinfo=zone),
    ).values_list("care_date", flat=True).distinct()
    return set(practice_days).union(checkin_days)


def garden_progress(user, today):
    days = care_days(user)
    count = len(days)
    thresholds = [stage[0] for stage in STAGES]
    stage = sum(count >= threshold for threshold in thresholds[1:])
    next_goal = thresholds[stage + 1] if stage < len(STAGES) - 1 else None
    steps = daily_steps(today)
    completed = set(user.recovery_activities.filter(
        garden_day=today, activity__in=[step.activity for step in steps],
    ).values_list("activity", flat=True))
    return {
        "care_count": count,
        "watered_today": today in days,
        "stage": stage,
        "stage_key": STAGES[stage][1],
        "stage_label": STAGES[stage][2],
        "next_goal": next_goal,
        "remaining": next_goal - count if next_goal else 0,
        "blooms": range(min(6, (count - thresholds[-1]) // 3 + 1)) if stage == len(STAGES) - 1 else (),
        "milestones": [
            {"day": threshold, "key": key, "label": label, "reached": count >= threshold, "current": index == stage}
            for index, (threshold, key, label) in enumerate(STAGES)
        ],
        "daily_steps": [{"step": step, "done": step.activity in completed} for step in steps],
    }
