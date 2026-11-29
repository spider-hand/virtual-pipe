import logging

from celery import shared_task

from pipesets.models.template import Template

logger = logging.getLogger(__name__)


@shared_task(name="pipesets.tasks.analyze_template", ignore_result=True)
def analyze_template(template_id):
    if Template.objects.filter(pk=template_id, status=Template.Status.QUEUED).exists():
        logger.info("Received template analysis job for %s", template_id)
