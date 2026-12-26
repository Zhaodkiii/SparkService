from .models import Task, TaskExecution, TaskMedical, TaskExercise, TaskDiet, TaskPlan


def deactivate(*, user, now):
    queries = (
        Task.objects.filter(creator=user),
        TaskExecution.objects.filter(user=user),
        TaskMedical.objects.filter(created_by=user),
        TaskExercise.objects.filter(created_by=user),
        TaskDiet.objects.filter(created_by=user),
        TaskPlan.objects.filter(creator=user),
    )
    return {rows.model._meta.label: rows.delete()[0] for rows in queries}
