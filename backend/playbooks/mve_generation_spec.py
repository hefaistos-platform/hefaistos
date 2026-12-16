"""Render an MVE draft's authored detection specification for the rule-generation prompt.

Pure module (no Django imports). It only re-states what the analyst authored in existing MVE
fields; it never derives, converts, rounds or infers values. Where something is not authored it
says so. Retrieved examples, lookups and measurements never flow through here.
"""
from __future__ import annotations

import json
import re
from typing import Any

SPEC_OPEN = '<mve_detection_specification>'
SPEC_CLOSE = '</mve_detection_specification>'
SPEC_TITLE = 'MVE DETECTION SPECIFICATION (analyst-authored; authoritative)'

# Hard limits. The specification is authoritative decision logic, so it is never shortened: when a
# limit is exceeded generation is refused with MveSpecTooLarge instead of dropping or clipping content.
MAX_NODES = 40
MAX_EDGES = 80
MAX_STRING = 4000
MAX_SPEC_CHARS = 30000
NOT_AUTHORED = 'NOT AUTHORED'

_SEQUENCE_NODE_TYPES = {'EVENT', 'RULE'}


class MveSpecTooLarge(ValueError):
    """The authored specification does not fit; ``reasons`` lists each limit that was exceeded."""

    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__('; '.join(reasons))


def _clip(value: Any, notes: list[str]) -> Any:
    """Return the value unchanged. A string over MAX_STRING is recorded in ``notes`` (never shortened)."""
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            notes.append(f'a value of {len(value)} characters exceeds the {MAX_STRING} character limit')
        return value
    if isinstance(value, dict):
        return {k: _clip(v, notes) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v, notes) for v in value]
    return value


def _json(value: Any, notes: list[str]) -> str:
    return json.dumps(_clip(value, notes), ensure_ascii=False)


def _present(value: Any) -> bool:
    return value not in (None, '', [], {})


def _collect(nodes: list[dict], key: str) -> list[tuple[str, Any]]:
    found = []
    for node in nodes:
        config = node.get('node_config') or {}
        if isinstance(config, dict) and _present(config.get(key)):
            found.append((node.get('label') or node.get('type') or 'node', config[key]))
    return found


def _span_lines(draft: dict, window: dict) -> list[str]:
    from playbooks.mve_export_preflight import LEGACY_DEFAULT_SPAN_MS, parse_span_ms
    lines = []
    nested = window.get('max_total_span_ms')
    scalar = draft.get('max_total_span_ms')
    nested_ms, scalar_ms = parse_span_ms(nested), parse_span_ms(scalar)
    nested_ok = isinstance(nested_ms, int) and not isinstance(nested_ms, bool)
    scalar_ok = isinstance(scalar_ms, int) and not isinstance(scalar_ms, bool)
    if _present(nested):
        lines.append(f'- max_total_span_ms = {nested} (milliseconds, authored in time_window_logic; '
                     'use exactly this bound, do not round, convert or widen it)')
    else:
        lines.append(f'- max_total_span_ms = {NOT_AUTHORED} in time_window_logic')
    if _present(window.get('max_inter_step_gap_ms')):
        lines.append(f"- max_inter_step_gap_ms = {window['max_inter_step_gap_ms']} (milliseconds, authored; "
                     'a gap between steps, not a whole-chain bound)')
    if nested_ok and scalar_ok and scalar_ms != nested_ms:
        if scalar_ms == LEGACY_DEFAULT_SPAN_MS:
            lines.append(f'- draft-level max_total_span_ms scalar = {scalar} is the stored default and is not '
                         f'treated as analyst intent; the authored bound is the time_window_logic value {nested}. '
                         'Report that the scalar was ignored as an unconfirmed default.')
        else:
            lines.append(f'- CONFLICT: draft-level max_total_span_ms scalar = {scalar} differs from '
                         f'time_window_logic.max_total_span_ms = {nested}. Neither is preferred; no rule may be '
                         'produced until the analyst makes them agree.')
    elif scalar_ok and not _present(nested):
        if scalar_ms == LEGACY_DEFAULT_SPAN_MS:
            lines.append(f'- draft-level max_total_span_ms scalar = {scalar} (unconfirmed: this equals the stored '
                         'default and may not be analyst intent; do not treat it as the authored sequence bound '
                         'and report that the span is unconfirmed)')
        else:
            lines.append(f'- draft-level max_total_span_ms = {scalar} (milliseconds, authored in the draft span '
                         'field; non-default value; use exactly this bound, do not round, convert or widen it)')
    elif _present(scalar) and not scalar_ok and not _present(nested):
        lines.append(f'- draft-level max_total_span_ms scalar = {scalar} (not a positive whole number of '
                     'milliseconds; unconfirmed)')
    return lines


def span_preflight(draft: dict, window: dict) -> list[dict]:
    """Timing diagnostics for generation, from the shared export preflight helpers (not reimplemented).

    Only error-severity items block generation; warnings are surfaced to the caller.
    """
    from playbooks.mve_export_preflight import check_nested_timing, check_span_conflicts
    return (check_nested_timing(window) +
            check_span_conflicts(draft.get('max_total_span_ms'), window))


def eql_unsupported_reasons(draft: dict, nodes: list[dict]) -> list[str]:
    """Known EQL gaps, detected only from structured authored node fields (never from free text).

    EQL has no windowed group-by aggregation or HAVING-style threshold, so a draft that authors a
    formula or threshold_logic on a node cannot be generated as an equivalent EQL rule. The
    measurement_model keys are NOT used: aggregation_keys and feature_set are required for every
    generation-ready draft, so they do not distinguish a pure sequence. A draft that needs
    aggregation without authoring a formula/threshold is not caught here; the UNSUPPORTED output
    rejection is the second line of defence.
    """
    reasons = []
    for key in ('formula', 'threshold_logic'):
        for label, _ in _collect(nodes, key):
            reasons.append(f'{key} is authored on node "{label}"')
    return reasons


_UNSUPPORTED_MARKER = re.compile(r'^[\s#/*;\-]*UNSUPPORTED\b|UNSUPPORTED\s+CLAUSE', re.IGNORECASE | re.MULTILINE)


def has_unsupported_marker(text: Any) -> bool:
    """True when model output explicitly marks a clause (or the rule) as UNSUPPORTED.

    Marker based only: it detects what the model said, not whether the rule is equivalent.
    """
    return bool(isinstance(text, str) and _UNSUPPORTED_MARKER.search(text))


def build_mve_detection_specification(draft: dict, nodes: list[dict], edges: list[dict] | None = None) -> str:
    """Return the specification text, complete, or raise ``MveSpecTooLarge``. Nothing is truncated.

    ``draft`` holds the authored sections (anchor_entity, max_total_span_ms, behavior_object,
    dimensions, measurement_model, time_window_logic, baseline_strategy, context_risk).
    ``nodes`` are dicts in step order with id/type/label/criteria/node_config.
    ``edges`` are dicts with source/target labels.
    """
    notes: list[str] = []
    behavior = draft.get('behavior_object') or {}
    measurement = draft.get('measurement_model') or {}
    window = draft.get('time_window_logic') or {}
    baseline = draft.get('baseline_strategy') or {}
    risk = draft.get('context_risk') or {}
    out = [SPEC_OPEN, SPEC_TITLE,
           'Everything below was written by the analyst in existing MVE fields. Implement it as stated.', '']

    out += ['ANCHOR AND BEHAVIOUR', f"- anchor_entity: {draft.get('anchor_entity') or NOT_AUTHORED}",
            f'- behavior_object: {_json(behavior, notes)}',
            f"- dimensions: {_json(draft.get('dimensions') or {}, notes)}", '']

    out += ['KEYS AND MEASUREMENT',
            f"- grouping_keys / aggregation_keys / feature_set / counted_action: {_json(measurement, notes)}", '']

    out += ['TIME FIELD, WINDOWS AND SPAN', f'- time_window_logic: {_json(window, notes)}']
    out += _span_lines(draft, window)
    out += ['- detection_window, lookback_window and envelope_window are separate scopes: keep each as '
            'authored; do not merge them or replace a rolling window with fixed bins.', '']

    stages = [n for n in nodes if n.get('type') in _SEQUENCE_NODE_TYPES]
    shown = nodes
    if len(nodes) > MAX_NODES:
        notes.append(f'{len(nodes)} nodes exceed the {MAX_NODES} node limit')
    out.append('NODES IN STEP ORDER (position = authored step order; configs are verbatim)')
    for position, node in enumerate(shown, start=1):
        row = f"- [{position}] {node.get('type')} \"{node.get('label') or ''}\""
        if node.get('criteria'):
            row += f" criteria={_json(node['criteria'], notes)}"
        if node.get('node_config'):
            row += f" node_config={_json(node['node_config'], notes)}"
        out.append(row)
    out.append('Ordered sequence stages (EVENT/RULE nodes by step order): ' +
               (' THEN '.join(f"\"{n.get('label') or n.get('type')}\"" for n in stages) or NOT_AUTHORED))
    out.append('Other node types are listed in step order for reference; their position is not a '
               'sequence stage.')
    shown_edges = edges or []
    if len(shown_edges) > MAX_EDGES:
        notes.append(f'{len(shown_edges)} edges exceed the {MAX_EDGES} edge limit')
    if shown_edges:
        out.append('Graph edges as drawn (not interpreted as ordering or branching; do not infer semantics):')
        out += [f"- {e.get('source')} -> {e.get('target')}" for e in shown_edges]
    out.append('')

    formulas = _collect(nodes, 'formula')
    thresholds = _collect(nodes, 'threshold_logic')
    out.append('FORMULAS AND THRESHOLDS')
    out.append('Formulas: ' + ('; '.join(f'{label}: {_json(v, notes)}' for label, v in formulas)
                               if formulas else 'none authored'))
    out.append('Thresholds: ' + ('; '.join(f'{label}: {_json(v, notes)}' for label, v in thresholds)
                                 if thresholds else 'none authored'))
    out.append('')

    out += ['BASELINE AND EXCLUSIONS', f'- baseline_strategy: {_json(baseline, notes)}',
            f"- benign overlaps / exclusions: {_json(risk.get('benign_overlaps') or [], notes)}",
            f"- expected_automation: {_json(risk.get('expected_automation') or '', notes)}", '']

    out += [
        'FIDELITY RULES',
        '- Keep exact distinct counts exact; do not use approximate counting (e.g. dcount/cardinality estimates) '
        'in place of them.',
        '- Keep rolling windows rolling; do not replace them with fixed bins or fixed time buckets.',
        '- Keep every comparison operator and numeric bound as authored (>= is not >). Do not change units or '
        'round the span.',
        '- Keep grouping and aggregation keys and the stage order as authored; Do not invent fields, tables or '
        'values: use only names that appear above. If a needed target field mapping is not stated, keep the '
        'authored name and say it is unconfirmed.',
        '- If the target language cannot express a clause exactly, do not approximate it silently. Put a comment '
        'line starting "UNSUPPORTED CLAUSE:" naming the clause at the top of the PRIMARY-RULE and list it in '
        'the GENERATION-SUMMARY and EXPECTED-BLIND-SPOTS. The application rejects any output carrying that marker '
        'and will not offer it as a rule. ' + 'Do not present an approximation as equivalent.',
        '- Generation is not verification: do not state or imply that any rule was tested, replayed or validated.',
    ]
    out.append(SPEC_CLOSE)
    text = '\n'.join(out)
    if len(text) > MAX_SPEC_CHARS:
        notes.append(f'the specification is {len(text)} characters, over the {MAX_SPEC_CHARS} character limit')
    if notes:
        raise MveSpecTooLarge(notes)
    return text


EQL_GUIDANCE = """EQL FORMAT GUIDANCE (MVE)
- Elastic EQL expresses ordered events with `sequence by <join keys> with maxspan=<n><unit> [event query] [event query]`; units include ms, s, m, h, d. Put the authored span in maxspan unchanged (e.g. 3000 ms -> maxspan=3000ms).
- Sequence stage order is the authored stage order. Use `by` for the authored grouping keys. Do not turn drawn graph edges into ordering.
- EQL does not provide group-by aggregation, HAVING-style thresholds, or rolling-window distinct counts across events. The `unique`, `count`, `head`, `tail` and `sort` pipes act on result events and are not equivalents of a windowed threshold; do not present them as such.
- If the specification needs such a clause, do not emit a partial sequence. Put a comment line starting "UNSUPPORTED CLAUSE:" naming the clause and the authored threshold at the top of the PRIMARY-RULE; the application rejects that output. Do not claim the EQL output is equivalent.
- Use only field names from the specification; do not invent ECS fields."""
