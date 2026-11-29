import logging

from celery import shared_task
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAIError
from pydantic import ValidationError

from pipesets.models.template import Template
from pipesets.models.template_contract import ContractError
from pipesets.template_analysis import AnalysisError, infer_template
from pipesets.utils.template import SampleError, load_samples

logger = logging.getLogger(__name__)


@shared_task(name="pipesets.tasks.analyze_template", ignore_result=True)
def analyze_template(template_id):
    claimed = Template.objects.filter(
        pk=template_id, status=Template.Status.QUEUED
    ).update(status=Template.Status.ANALYZING, failure_reason="")
    if not claimed:
        return

    try:
        template = Template.objects.get(pk=template_id)
        definition, metadata = infer_template(load_samples(template))
    except (AnalysisError, SampleError, ContractError) as error:
        reason = str(error)
    except APITimeoutError:
        reason = "OpenAI analysis timed out after bounded retries. Retry analysis."
    except APIConnectionError:
        reason = "Cannot connect to OpenAI after bounded retries. Check network access."
    except APIStatusError as error:
        reason = f"OpenAI returned HTTP {error.status_code}. Check credentials, quota, or service availability."
    except ValidationError, ValueError, TypeError, ArithmeticError, KeyError:
        reason = "Sample parsing or template validation failed. Check file structure, size limits, ranges, and key references."
    except OpenAIError:
        reason = "OpenAI returned an invalid or incomplete analysis response."
    except Exception as error:
        # Provider and parser exceptions can contain sample data or credentials.
        logger.error(
            "Template analysis failed for %s (%s)", template_id, type(error).__name__
        )
        reason = "Template analysis failed. Check storage availability and worker configuration."
    else:
        Template.objects.filter(
            pk=template_id, status=Template.Status.ANALYZING
        ).update(
            status=Template.Status.SUCCEEDED,
            definition=definition,
            analysis_metadata=metadata,
            failure_reason="",
        )
        return

    Template.objects.filter(pk=template_id, status=Template.Status.ANALYZING).update(
        status=Template.Status.FAILED,
        failure_reason=reason,
    )
