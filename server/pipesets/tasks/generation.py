import logging

from celery import shared_task
from django.db import transaction

from pipesets.dataset_generation import GenerationError, generate_entities
from pipesets.models import Generation

logger = logging.getLogger(__name__)


@shared_task(name="pipesets.tasks.generate_dataset", ignore_result=True)
def generate_dataset(generation_id):
    claimed = Generation.objects.filter(
        pk=generation_id, status=Generation.Status.QUEUED
    ).update(status=Generation.Status.GENERATING, failure_reason="")
    if not claimed:
        return

    try:
        with transaction.atomic():
            generation = (
                Generation.objects.select_for_update()
                .select_related("template")
                .get(pk=generation_id)
            )
            generate_entities(generation)
            generation.status = Generation.Status.SUCCEEDED
            generation.save(update_fields=["status"])
    except GenerationError as error:
        reason = str(error)
    except Generation.DoesNotExist:
        return
    except Exception:
        logger.exception("Dataset generation failed for %s", generation_id)
        reason = (
            "Dataset generation failed. Check worker logs and database availability."
        )
    else:
        return

    Generation.objects.filter(
        pk=generation_id, status=Generation.Status.GENERATING
    ).update(status=Generation.Status.FAILED, failure_reason=reason)
