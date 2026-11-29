from celery import shared_task


@shared_task(name="pipesets.tasks.generate_dataset", ignore_result=True)
def generate_dataset(generation_id):
    # shortcut: leave queued until dataset generation replaces this placeholder.
    pass
