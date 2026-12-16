"""Render an MVE draft's authored detection specification for the rule-generation prompt.

Pure module (no Django imports). It only re-states what the analyst authored in existing MVE
fields; it never derives, converts, rounds or infers values. Where something is not authored it
says so. Retrieved examples, lookups and measurements never flow through here.
"""
from __future__ import annotations

import json
from typing import Any

SPEC_OPEN = '<mve_detection_specification>'
SPEC_CLOSE = '</mve_detection_specification>'
SPEC_TITLE = 'MVE DETECTION SPECIFICATION (analyst-authored; authoritative)'

MAX_NODES = 40
MAX_EDGES = 80
MAX_STRING = 600
NOT_AUTHORED = 'NOT AUTHORED'

_SEQUENCE_NODE_TYPES = {'EVENT', 'RULE'}


def _clip(value: Any, notes: list[str]) -> Any:
    """Bound long strings so the section stays small. Short authored values are untouched."""
    if isinstance(value, str):
        if len(value) > MAX_STRING:
            notes.append('truncated')
            return value[:MAX_STRING] + '...[truncated]'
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
    lines = []
    nested = window.get('max_total_span_ms')
    scalar = draft.get('max_total_span_ms')
    if _present(nested):
        lines.append(f'- max_total_span_ms = {nested} (milliseconds, authored in time_window_logic; '
                     'use exactly this bound, do not round, convert or widen it)')
    else:
        lines.append(f'- max_total_span_ms = {NOT_AUTHORED} in time_window_logic')
    if _present(window.get('max_inter_step_gap_ms')):
        lines.append(f"- max_inter_step_gap_ms = {window['max_inter_step_gap_ms']} (milliseconds, authored; "
                     'a gap between steps, not a whole-chain bound)')
    if scalar is not None and _present(nested) and scalar != nested:
        lines.append(f'- CONFLICT: draft-level max_total_span_ms scalar = {scalar} differs from the authored '
                     f'time_window_logic value {nested}. The authored time_window_logic value is the one to '
                     'implement; do not choose between them silently, and report this conflict in the '
                     'GENERATION-SUMMARY.')
    elif scalar is not None and not _present(nested):
        lines.append(f'- draft-level max_total_span_ms scalar = {scalar} (unconfirmed: it may be a stored '
                     'default rather than analyst intent; do not treat it as the authored sequence bound and '
                     'report that the span is unconfirmed)')
    return lines


def build_mve_detection_specification(draft: dict, nodes: list[dict], edges: list[dict] | None = None) -> str:
    """Return the bounded specification text.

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
    shown = nodes[:MAX_NODES]
    if len(nodes) > MAX_NODES:
        notes.append('truncated')
    out.append('NODES IN STEP ORDER (position = authored step order; configs are verbatim)')
    for position, node in enumerate(shown, start=1):
        row = f"- [{position}] {node.get('type')} \"{node.get('label') or ''}\""
        if node.get('criteria'):
            row += f" criteria={_json(node['criteria'], notes)}"
        if node.get('node_config'):
            row += f" node_config={_json(node['node_config'], notes)}"
        out.append(row)
    if len(nodes) > MAX_NODES:
        out.append(f'- ... {len(nodes) - MAX_NODES} further nodes omitted [truncated]')
    out.append('Ordered sequence stages (EVENT/RULE nodes by step order): ' +
               (' THEN '.join(f"\"{n.get('label') or n.get('type')}\"" for n in stages[:MAX_NODES]) or NOT_AUTHORED))
    out.append('Other node types are listed in step order for reference; their position is not a '
               'sequence stage.')
    shown_edges = (edges or [])[:MAX_EDGES]
    if shown_edges:
        out.append('Graph edges as drawn (not interpreted as ordering or branching; do not infer semantics):')
        out += [f"- {e.get('source')} -> {e.get('target')}" for e in shown_edges]
        if len(edges or []) > MAX_EDGES:
            notes.append('truncated')
            out.append('- ... further edges omitted [truncated]')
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
        '- If the target language cannot express a clause exactly, do not approximate it silently. Leave the clause '
        'out of the rule logic, write a comment line starting "UNSUPPORTED CLAUSE:" naming it, and list it in '
        'the GENERATION-SUMMARY and EXPECTED-BLIND-SPOTS. ' + 'Do not present an approximation as equivalent.',
        '- Generation is not verification: do not state or imply that any rule was tested, replayed or validated.',
    ]
    if notes:
        out.append('Note: some long values or nodes in this section were truncated [truncated] for size.')
    out.append(SPEC_CLOSE)
    return '\n'.join(out)


EQL_GUIDANCE = """EQL FORMAT GUIDANCE (MVE)
- Elastic EQL expresses ordered events with `sequence by <join keys> with maxspan=<n><unit> [event query] [event query]`; units include ms, s, m, h, d. Put the authored span in maxspan unchanged (e.g. 3000 ms -> maxspan=3000ms).
- Sequence stage order is the authored stage order. Use `by` for the authored grouping keys. Do not turn drawn graph edges into ordering.
- EQL does not provide group-by aggregation, HAVING-style thresholds, or rolling-window distinct counts across events. The `unique`, `count`, `head`, `tail` and `sort` pipes act on result events and are not equivalents of a windowed threshold; do not present them as such.
- If the specification needs such a clause (for example "at least N distinct targets in a rolling window"), emit only the sequence part that EQL can express, add a comment line starting "UNSUPPORTED CLAUSE:" naming the clause and the authored threshold, and report it in the GENERATION-SUMMARY and EXPECTED-BLIND-SPOTS. A different rule type or query language is needed for that clause; do not claim the EQL output is equivalent.
- Use only field names from the specification; do not invent ECS fields."""
