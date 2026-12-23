"""
AI generation worker.

Listens to the RabbitMQ 'ai.generation.requested' routing key and processes
async AI generation tasks (generate rule, suggest improvements, generate similar
rules, populate workbench from threat report) following the same pattern as
services/opentide_enrichment_worker.py.
"""
import json
import logging
import os
import sys
import time
from pathlib import Path

import pika

# --- Bootstrap Django ---
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.append(str(BACKEND_DIR))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

import django  # noqa: E402
django.setup()

logger = logging.getLogger(__name__)

# --- RabbitMQ configuration ---
RABBITMQ_HOST = os.environ.get('RABBITMQ_HOST', 'rabbitmq')
RABBITMQ_USER = os.environ.get('RABBITMQ_USER', 'guest')
RABBITMQ_PORT = int(os.environ.get('RABBITMQ_PORT', '5672'))
EXCHANGE_NAME = 'hefaistos_events'
QUEUE_NAME = 'ai_generation_tasks'
ROUTING_KEY = 'ai.generation.requested'
# Historical setting name: total validation attempts, including the initial generated draft.
AI_RULE_REPAIR_MAX_ATTEMPTS = max(1, min(int(os.environ.get('AI_RULE_REPAIR_MAX_ATTEMPTS', '3')), 4))
AI_RAG_MIN_QUALITY_SCORE = max(0, min(int(os.environ.get('AI_RAG_MIN_QUALITY_SCORE', '75')), 100))
AI_RAG_MIN_SIMILARITY = max(0.0, min(float(os.environ.get('AI_RAG_MIN_SIMILARITY', '0.25')), 1.0))
AI_CONFIDENCE_AUTO_ACCEPT = max(0, min(int(os.environ.get('AI_CONFIDENCE_AUTO_ACCEPT', '90')), 100))
AI_CONFIDENCE_REVIEW_ACCEPT = max(0, min(int(os.environ.get('AI_CONFIDENCE_REVIEW_ACCEPT', '75')), 100))


def _parse_phase_formats(raw_value: str | None, default: str) -> set[str]:
    tokens = [token.strip().upper() for token in str(raw_value or default).split(',')]
    return {token for token in tokens if token}


AI_VALIDATION_GATE_FORMATS = _parse_phase_formats(
    os.environ.get('AI_VALIDATION_GATE_FORMATS'),
    'KQL,SPL',
)


def _read_secret(secret_name: str) -> str | None:
    path = f"/run/secrets/{secret_name}"
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


RABBITMQ_PASS = os.environ.get('RABBITMQ_PASS') or _read_secret('rabbitmq_pass') or 'guest'


def _mark_reference_files_used(reference_context: list[dict]):
    from ai_assistant.rag_templates import mark_reference_files_used

    mark_reference_files_used(reference_context)


def _resolve_rag_language(language_hint: str | None, *, rule_content: str | None = None) -> str | None:
    from ai_assistant.rag_templates import normalize_rag_language

    normalized = normalize_rag_language(language_hint, fallback='')
    if normalized:
        return normalized

    if rule_content and str(rule_content).strip():
        try:
            from rules.utils import detect_rule_format

            detected = detect_rule_format(str(rule_content))
            return normalize_rag_language(detected, fallback='')
        except Exception:
            return None
    return None


def _score_schema_match(rule_content: str, reference_context: list[dict]) -> float:
    content = str(rule_content or '').lower()
    if not content or not reference_context:
        return 0.0

    hints: set[str] = set()
    for ref in reference_context:
        schema_context = ref.get('schema_context') if isinstance(ref, dict) else None
        if not isinstance(schema_context, dict):
            continue
        for value in schema_context.values():
            if isinstance(value, (list, tuple, set)):
                hints.update(str(item).strip().lower() for item in value if str(item).strip())
            elif isinstance(value, dict):
                hints.update(str(item).strip().lower() for item in value.values() if str(item).strip())
            else:
                text = str(value or '').strip().lower()
                if text:
                    hints.add(text)

    if not hints:
        return 0.5

    matched = sum(1 for hint in list(hints)[:24] if hint in content)
    denominator = max(1, min(len(hints), 24))
    return max(0.0, min(matched / denominator, 1.0))


def _compute_confidence_score(*, rule_content: str, output_format: str, reference_context: list[dict], validation_result: dict) -> tuple[int, str]:
    validation_pass = bool(validation_result.get('is_valid'))
    syntax_errors = [
        issue for issue in (validation_result.get('issues') or [])
        if str(issue.get('severity') or '').lower() == 'error'
    ]
    if syntax_errors:
        return 0, 'REJECT'

    similarities = [float(ref.get('score') or 0.0) for ref in reference_context if isinstance(ref, dict)]
    avg_similarity = (sum(similarities) / len(similarities)) if similarities else 0.0
    quality_scores = [int(ref.get('quality_score') or 0) for ref in reference_context if isinstance(ref, dict)]
    avg_quality = (sum(quality_scores) / len(quality_scores)) if quality_scores else 0.0
    golden_ratio = (
        sum(1 for ref in reference_context if bool(ref.get('golden_template'))) / len(reference_context)
        if reference_context else 0.0
    )

    try:
        from rules.utils import detect_rule_format
        detected_format = detect_rule_format(rule_content or '')
    except Exception:
        detected_format = 'OTHER'
    format_match = 1.0 if detected_format in {'OTHER', str(output_format or '').upper()} else 0.0
    schema_match = _score_schema_match(rule_content, reference_context)

    score = (
        (avg_similarity * 100.0) * 0.35
        + avg_quality * 0.30
        + (schema_match * 100.0) * 0.15
        + (100.0 if validation_pass else 0.0) * 0.15
        + (format_match * 100.0) * 0.05
    )
    if reference_context:
        score += golden_ratio * 4.0
    confidence = max(0, min(int(round(score)), 100))
    if confidence >= AI_CONFIDENCE_AUTO_ACCEPT:
        return confidence, 'AUTO_ACCEPT'
    if confidence >= AI_CONFIDENCE_REVIEW_ACCEPT:
        return confidence, 'ACCEPT_WITH_REVIEW'
    return confidence, 'REJECT'


def _run_generate_rule(task) -> dict:
    """Execute generate_rule_bundle for the given task and return a result dict."""
    from ai_assistant.models import UserAISettings
    from ai_assistant.schema import _get_effective_ai_settings
    from ai_assistant.engine import generate_rule_bundle, repair_rule_with_validation_feedback
    from ai_assistant.rag_templates import (
        build_reference_context_prompt,
        retrieve_reference_context,
    )
    from rules.validation_gateway import validate_rule_content as validate_rule_content_gateway

    if task.organization_id != task.user.organization_id:
        raise ValueError('Task organization no longer matches the user. Start a new generation.')

    user_settings = UserAISettings.objects.get(user=task.user)
    effective = _get_effective_ai_settings(user_settings)

    context = task.input_data.get('playbook_context', {})
    output_format = task.input_data.get('output_format', 'KQL')
    rag_language = _resolve_rag_language(output_format)
    repository_id = task.input_data.get('repository_id') or (context.get('repository_id') if isinstance(context, dict) else None)
    repository_name = task.input_data.get('repository_name') or (context.get('repository_name') if isinstance(context, dict) else None)

    reference_context = []
    rag_status = 'UNSUPPORTED_LANGUAGE'
    if rag_language:
        try:
            org_id = task.organization_id
            reference_context = retrieve_reference_context(
                playbook_context=context or {},
                language=rag_language,
                organization_id=str(org_id) if org_id else None,
                repository_id=str(repository_id) if repository_id else None,
                repository_name=str(repository_name) if repository_name else None,
                source_repo=str(repository_name) if repository_name else None,
                min_quality_score=AI_RAG_MIN_QUALITY_SCORE,
                min_similarity=AI_RAG_MIN_SIMILARITY,
                limit=6,
            )
            rag_status = 'FOUND' if reference_context else 'NO_MATCHES'
            if reference_context:
                context = {
                    **(context or {}),
                    'reference_context_prompt': build_reference_context_prompt(reference_context),
                }
        except Exception as exc:
            rag_status = 'RETRIEVAL_FAILED'
            logger.warning("RAG retrieval failed for task %s: %s", task.id, exc)

    def record_prompt(provenance):
        task.prompt_provenance = {
            **provenance,
            'context': context,
            'reference_context': reference_context,
            'rag_status': rag_status,
        }
        task.save(update_fields=['prompt_provenance'])

    bundle, provider = generate_rule_bundle(
        effective, context, output_format,
        organization_id=task.organization_id,
        on_prompt_prepared=record_prompt,
    )

    gate_enabled = str(output_format or '').upper() in AI_VALIDATION_GATE_FORMATS
    current_rule = str(bundle.get('primary_rule') or '').strip()
    validation_result = validate_rule_content_gateway(
        format_name=output_format,
        context=current_rule,
        position=len(current_rule),
    )
    repair_attempts = 0
    # The repair prompt carries only the rule text and validator issues, never the authored MVE detection
    # specification, so a "repair" could silently change span/window/threshold semantics. Contexts that
    # carry that specification are therefore never repaired; the invalid result stays advisory.
    has_mve_spec = bool(isinstance(context, dict) and context.get('mve_detection_specification'))
    for attempt in range(1, AI_RULE_REPAIR_MAX_ATTEMPTS + 1):
        if not gate_enabled or has_mve_spec:
            break
        if validation_result.get('is_valid'):
            break
        if attempt >= AI_RULE_REPAIR_MAX_ATTEMPTS:
            break
        repair_attempts = attempt
        repaired_rule, _repair_provider = repair_rule_with_validation_feedback(
            effective,
            rule_content=current_rule,
            output_format=output_format,
            validation_issues=validation_result.get('issues') or [],
            reference_context_prompt=(context or {}).get('reference_context_prompt'),
            attempt_number=attempt,
        )
        if not repaired_rule:
            break
        current_rule = repaired_rule.strip()
        validation_result = validate_rule_content_gateway(
            format_name=output_format,
            context=current_rule,
            position=len(current_rule),
        )

    bundle['primary_rule'] = current_rule
    confidence_score, confidence_decision = _compute_confidence_score(
        rule_content=current_rule,
        output_format=output_format,
        reference_context=reference_context,
        validation_result=validation_result,
    )
    # Always return a generated draft rule to the caller when generation produced text.
    # Guardrails remain advisory metadata for UI/operator decisions.
    accepted = bool(current_rule)
    guardrail_passed = bool(validation_result.get('is_valid')) and confidence_decision != 'REJECT' if gate_enabled else True

    artifacts = {}
    if accepted and guardrail_passed:
        from ai_assistant.rule_feedback import capture_generation
        artifacts = capture_generation(task.user, bundle, output_format.upper(), task.prompt_provenance,
            task=task, workbench_id=task.input_data.get('playbook_id'),
            context_kind='workbench' if task.input_data.get('playbook_id') else 'standalone')
        for variant, key in (('primary', 'primary_rule'), ('quick_win', 'quick_win_rule'), ('robust', 'robust_rule')):
            if variant in artifacts:
                bundle[key] = artifacts[variant].content

    _mark_reference_files_used(reference_context)
    if gate_enabled:
        validation_status = 'VALID' if validation_result.get('is_valid') else 'INVALID'
    else:
        validation_status = 'SKIPPED_PHASE_ROLLOUT'
    if gate_enabled and not guardrail_passed:
        validation_status = 'ADVISORY_REVIEW_REQUIRED'

    return {
        'rule': bundle.get('primary_rule') if accepted else None,
        'rejected_rule_draft': None,
        'quick_win_rule': bundle.get('quick_win_rule'),
        'robust_rule': bundle.get('robust_rule'),
        'generation_summary': bundle.get('generation_summary'),
        'correlation_ideas': bundle.get('correlation_ideas'),
        'expected_blind_spots': bundle.get('expected_blind_spots'),
        'test_guidance': bundle.get('test_guidance'),
        **({'traceability': bundle['traceability'], 'traceability_rule_repaired': repair_attempts > 0 and bool(current_rule)}
           if bundle.get('traceability') else {}),
        'provider_used': provider,
        'output_format': output_format,
        'reference_context': reference_context,
        'source': 'ai',
        'validation_status': validation_status,
        'validation_issues': validation_result.get('issues') or [],
        'confidence_score': confidence_score,
        'confidence_decision': confidence_decision,
        'guardrail_passed': guardrail_passed,
        'grounded_template_ids': [str(item.get('id')) for item in reference_context if isinstance(item, dict)],
        'repair_attempts': repair_attempts,
        'generation_artifacts': {variant: str(artifact.id) for variant, artifact in artifacts.items()},
    }


def _run_suggest_improvements(task) -> dict:
    """Execute suggest_rule_improvements for the given task and return a result dict."""
    import re
    from ai_assistant.models import UserAISettings
    from ai_assistant.schema import _get_effective_ai_settings
    from ai_assistant.engine import suggest_rule_improvements
    from ai_assistant.rag_templates import build_reference_context_prompt, retrieve_reference_context

    user_settings = UserAISettings.objects.get(user=task.user)
    effective = _get_effective_ai_settings(user_settings)

    rule_content = task.input_data.get('rule_content', '')
    rule_format = task.input_data.get('rule_format', 'KQL')
    playbook_context = task.input_data.get('playbook_context') if isinstance(task.input_data.get('playbook_context'), dict) else {}
    rag_language = _resolve_rag_language(rule_format, rule_content=rule_content)

    reference_context = []
    if rag_language:
        try:
            org_id = getattr(getattr(task.user, 'organization', None), 'id', None)
            repository_id = task.input_data.get('repository_id') or playbook_context.get('repository_id')
            repository_name = task.input_data.get('repository_name') or playbook_context.get('repository_name')
            reference_context = retrieve_reference_context(
                playbook_context=playbook_context,
                rule_content=rule_content,
                language=rag_language,
                organization_id=str(org_id) if org_id else None,
                repository_id=str(repository_id) if repository_id else None,
                repository_name=str(repository_name) if repository_name else None,
                source_repo=str(repository_name) if repository_name else None,
                min_quality_score=AI_RAG_MIN_QUALITY_SCORE,
                min_similarity=AI_RAG_MIN_SIMILARITY,
                limit=6,
            )
            if reference_context:
                playbook_context = {
                    **(playbook_context or {}),
                    'reference_context_prompt': build_reference_context_prompt(reference_context),
                }
        except Exception as exc:
            logger.warning("RAG retrieval failed for suggest task %s: %s", task.id, exc)

    suggestions_text, provider = suggest_rule_improvements(
        effective,
        rule_content,
        rule_format,
        playbook_context,
    )
    _mark_reference_files_used(reference_context)

    improved_rule = None
    marker_match = re.search(
        r'[ \t]*---IMPROVED-RULE-START---[ \t]*\r?\n(.*?)\r?\n[ \t]*---IMPROVED-RULE-END---',
        suggestions_text,
        re.DOTALL,
    )
    if marker_match:
        improved_rule = marker_match.group(1).strip()
        suggestions_display = re.sub(
            r'\n?[ \t]*---IMPROVED-RULE-START---[ \t]*\r?\n.*?\r?\n[ \t]*---IMPROVED-RULE-END---[ \t]*\n?',
            '',
            suggestions_text,
            flags=re.DOTALL,
        ).strip()
    else:
        suggestions_display = suggestions_text

    return {
        'suggestions': suggestions_display,
        'improved_rule': improved_rule,
        'provider_used': provider,
        'reference_context': reference_context,
    }


def _run_generate_similar(task) -> dict:
    """Execute generate_similar_rules for the given task and return a result dict."""
    import re
    from ai_assistant.models import UserAISettings
    from ai_assistant.schema import _get_effective_ai_settings
    from ai_assistant.engine import generate_similar_rules
    from ai_assistant.rag_templates import build_reference_context_prompt, retrieve_reference_context

    user_settings = UserAISettings.objects.get(user=task.user)
    effective = _get_effective_ai_settings(user_settings)

    rule_content = task.input_data.get('rule_content', '')
    rule_format = task.input_data.get('rule_format', 'KQL')
    variation_type = task.input_data.get('variation_type', 'technique')
    num_variations = task.input_data.get('num_variations', 3)
    target_format = task.input_data.get('target_format')
    custom_instructions = task.input_data.get('custom_instructions')
    playbook_context = task.input_data.get('playbook_context') if isinstance(task.input_data.get('playbook_context'), dict) else {}

    source_fmt = (rule_format or 'KQL').upper()
    target_fmt = (target_format or source_fmt).upper()
    rag_language = _resolve_rag_language(target_fmt) or _resolve_rag_language(source_fmt, rule_content=rule_content)

    reference_context = []
    if rag_language:
        try:
            org_id = getattr(getattr(task.user, 'organization', None), 'id', None)
            repository_id = task.input_data.get('repository_id') or playbook_context.get('repository_id')
            repository_name = task.input_data.get('repository_name') or playbook_context.get('repository_name')
            reference_context = retrieve_reference_context(
                playbook_context=playbook_context,
                rule_content=rule_content,
                additional_text=custom_instructions,
                language=rag_language,
                organization_id=str(org_id) if org_id else None,
                repository_id=str(repository_id) if repository_id else None,
                repository_name=str(repository_name) if repository_name else None,
                source_repo=str(repository_name) if repository_name else None,
                min_quality_score=AI_RAG_MIN_QUALITY_SCORE,
                min_similarity=AI_RAG_MIN_SIMILARITY,
                limit=6,
            )
            if reference_context:
                playbook_context = {
                    **(playbook_context or {}),
                    'reference_context_prompt': build_reference_context_prompt(reference_context),
                }
        except Exception as exc:
            logger.warning("RAG retrieval failed for similar-rules task %s: %s", task.id, exc)

    generated_text, provider = generate_similar_rules(
        effective,
        rule_content,
        rule_format,
        playbook_context,
        variation_type,
        num_variations,
        target_format,
        custom_instructions,
    )
    _mark_reference_files_used(reference_context)

    # Normalize separator variants
    generated_text = re.sub(
        r'(?m)^\s*-{3,}\s*RULE\s*-{3,}\s*$',
        '---RULE---',
        generated_text,
        flags=re.IGNORECASE,
    )
    num_generated = generated_text.count('---RULE---') + 1 if '---RULE---' in generated_text else 1

    return {
        'generated_rules': generated_text,
        'provider_used': provider,
        'variation_type': variation_type,
        'num_generated': num_generated,
        'reference_context': reference_context,
    }


def _run_populate_workbench_from_threat_report(task) -> dict:
    """Extract structured workbench payload from a threat report PDF."""
    from ai_assistant.models import UserAISettings
    from ai_assistant.schema import _get_effective_ai_settings
    from ai_assistant.engine import extract_threat_report_workbench_payload

    user_settings = UserAISettings.objects.get(user=task.user)
    effective = _get_effective_ai_settings(user_settings)

    file_content = task.input_data.get('file_content', '')
    filename = task.input_data.get('filename', 'threat-report.pdf')
    logger.warning(
        "Threat-report task started in worker: task_id=%s user=%s filename=%s payload_chars=%d",
        task.id,
        getattr(task.user, 'username', 'unknown'),
        filename,
        len(file_content or ''),
    )

    result, provider = extract_threat_report_workbench_payload(
        effective,
        file_content,
        filename,
    )
    logger.warning(
        "Threat-report task AI call finished: task_id=%s provider=%s warnings=%d",
        task.id,
        provider,
        len(result.get('parse_warnings', []) or []),
    )

    return {
        'provider_used': provider,
        'filename': filename,
        'parsed_payload': result.get('parsed_payload', {}),
        'parse_warnings': result.get('parse_warnings', []),
        'raw_response': result.get('raw_response', ''),
    }


def _run_prompt_improvement(task):
    from ai_assistant.improvements import run_suggestion
    return run_suggestion(task)


def _run_prompt_evaluation(task):
    from ai_assistant.improvements import run_evaluation
    return run_evaluation(task)


_TASK_HANDLERS = {
    'DRAFT_PROMPT_IMPROVEMENT': _run_prompt_improvement,
    'EVALUATE_PROMPT_IMPROVEMENT': _run_prompt_evaluation,
    'GENERATE_RULE': _run_generate_rule,
    'SUGGEST_IMPROVEMENTS': _run_suggest_improvements,
    'GENERATE_SIMILAR': _run_generate_similar,
    'POPULATE_THREAT_REPORT': _run_populate_workbench_from_threat_report,
}


def process_ai_task(task_id: str) -> None:
    """Fetch the task from DB, run the AI call, and update the task record."""
    from django.utils import timezone
    from ai_assistant.models import AIGenerationTask

    started_at = timezone.now()
    claimed = AIGenerationTask.objects.filter(
        pk=task_id,
        status=AIGenerationTask.TaskStatus.PENDING,
    ).update(
        status=AIGenerationTask.TaskStatus.RUNNING,
        started_at=started_at,
    )
    if claimed != 1:
        current = AIGenerationTask.objects.filter(pk=task_id).values_list('status', flat=True).first()
        if current is None:
            logger.error("AIGenerationTask %s not found; skipping.", task_id)
        else:
            logger.warning(
                "AIGenerationTask %s was already claimed (status=%s); worker will skip duplicate processing.",
                task_id,
                current,
            )
        return

    try:
        task = AIGenerationTask.objects.select_related('user').get(pk=task_id)
    except AIGenerationTask.DoesNotExist:
        logger.error("AIGenerationTask %s disappeared after claim; skipping.", task_id)
        return

    task.status = AIGenerationTask.TaskStatus.RUNNING
    task.started_at = started_at
    logger.warning(
        "AIGenerationTask %s picked by worker and marked RUNNING (type=%s).",
        task_id,
        task.task_type,
    )

    handler = _TASK_HANDLERS.get(task.task_type)
    if handler is None:
        task.status = AIGenerationTask.TaskStatus.FAILED
        task.error_message = f"Unknown task type: {task.task_type}"
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'error_message', 'completed_at'])
        logger.error("AIGenerationTask %s has unknown task_type '%s'.", task_id, task.task_type)
        return

    try:
        result_data = handler(task)
        task.status = AIGenerationTask.TaskStatus.COMPLETED
        task.result_data = result_data
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'result_data', 'completed_at'])
        logger.warning("AIGenerationTask %s (%s) completed successfully.", task_id, task.task_type)
        if (task.input_data or {}).get('maieutic_workbench_id'):
            try:
                from ai_assistant.maieutic_workbench import apply_generation_result
                apply_generation_result(task, result_data)
            except Exception:  # the rule stays in the task result; never fail the task over the write-back
                logger.exception("Could not store Maieutic result of task %s in its workbench", task_id)
    except Exception as exc:
        task.status = AIGenerationTask.TaskStatus.FAILED
        task.error_message = str(exc)
        task.completed_at = timezone.now()
        task.save(update_fields=['status', 'error_message', 'completed_at'])
        logger.exception("AIGenerationTask %s (%s) failed: %s", task_id, task.task_type, exc)


def on_message_received(ch, method, properties, body):
    logger.warning("Worker received message with routing key: %s", method.routing_key)

    try:
        payload = json.loads(body.decode('utf-8'))
    except json.JSONDecodeError:
        logger.error("Could not decode message body as JSON; acknowledging and skipping.")
        ch.basic_ack(delivery_tag=method.delivery_tag)
        return

    if method.routing_key == ROUTING_KEY:
        task_id = payload.get('task_id')
        if not task_id:
            logger.error("Payload missing 'task_id'; acknowledging and skipping.")
            ch.basic_ack(delivery_tag=method.delivery_tag)
            return
        process_ai_task(task_id)
    else:
        logger.warning("Received unexpected routing key: %s", method.routing_key)

    ch.basic_ack(delivery_tag=method.delivery_tag)


def run_worker(max_retries: int = 10, retry_delay: int = 5) -> None:
    """Connect to RabbitMQ and start consuming AI generation tasks."""
    credentials = pika.PlainCredentials(RABBITMQ_USER, RABBITMQ_PASS)

    for attempt in range(1, max_retries + 1):
        try:
            parameters = pika.ConnectionParameters(
                host=RABBITMQ_HOST,
                port=RABBITMQ_PORT,
                credentials=credentials,
                heartbeat=60,
                blocked_connection_timeout=300,
                connection_attempts=3,
                retry_delay=2,
            )
            connection = pika.BlockingConnection(parameters)
            channel = connection.channel()

            channel.exchange_declare(exchange=EXCHANGE_NAME, exchange_type='topic', durable=True)
            channel.queue_declare(queue=QUEUE_NAME, durable=True)
            channel.queue_bind(exchange=EXCHANGE_NAME, queue=QUEUE_NAME, routing_key=ROUTING_KEY)

            # Process one message at a time
            channel.basic_qos(prefetch_count=1)
            channel.basic_consume(queue=QUEUE_NAME, on_message_callback=on_message_received)

            logger.info(
                "AI generation worker started. Listening on queue '%s' (routing key '%s').",
                QUEUE_NAME,
                ROUTING_KEY,
            )
            channel.start_consuming()
        except pika.exceptions.AMQPConnectionError as exc:
            logger.warning(
                "RabbitMQ connection failed (attempt %d/%d): %s", attempt, max_retries, exc
            )
            if attempt < max_retries:
                time.sleep(retry_delay)
            else:
                logger.error("Exhausted retries. Exiting.")
                raise
        except KeyboardInterrupt:
            logger.info("Worker stopped by keyboard interrupt.")
            break


if __name__ == '__main__':
    run_worker()
