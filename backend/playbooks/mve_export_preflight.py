"""Dependency-free export preflight for MVE drafts.

No OpenTIDE consumer or schema for ``VelocityDetection`` exists in this repository
(only the compiler that writes it), so the representation of FEATURE / DECISION /
BASELINE / CONTEXT / DECEPTION nodes and of graph edges is *unconfirmed*. The compiler
flattens every non-EVENT node to ``type: rule`` and drops ``node_config`` and edges.
Until a consumer confirms a representation, those drafts are refused before any
download, Git, append or lifecycle effect. EVENT/RULE chains are unaffected.

Sequence timing: the model scalar ``max_total_span_ms`` and the nested
``time_window_logic.max_total_span_ms`` / ``max_inter_step_gap_ms`` are not assumed to
be equivalent. Values are never rewritten; conflicts are reported.

Inputs are plain dicts so the module can be tested without Django.
Each diagnostic: {'path', 'code', 'message', 'severity': 'error'|'warning'}.
"""
from __future__ import annotations

from typing import Any

EXPORTABLE_NODE_TYPES = {'EVENT', 'RULE'}
# Model default for MveDraft.max_total_span_ms. Not evidence of analyst intent.
LEGACY_DEFAULT_SPAN_MS = 800

_ABSENT = object()


def _diag(path: str, code: str, message: str, severity: str = 'error') -> dict[str, str]:
    return {'path': path, 'code': code, 'message': message, 'severity': severity}


def parse_span_ms(value: Any) -> Any:
    """Return positive int ms, ``_ABSENT`` for None/''/0, or ``None`` when malformed."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return _ABSENT
    if isinstance(value, bool):
        return None
    if isinstance(value, float):
        if value != int(value):
            return None
        value = int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text.isdigit():
            return None
        value = int(text)
    if not isinstance(value, int):
        return None
    if value < 0:
        return None
    if value == 0:
        return _ABSENT
    return value


def check_nested_timing(time_window_logic: Any) -> list[dict[str, str]]:
    """Checks on the nested keys alone (no scalar): malformed values, gap > span."""
    out: list[dict[str, str]] = []
    if not isinstance(time_window_logic, dict):
        return out
    parsed = {}
    for key in ('max_total_span_ms', 'max_inter_step_gap_ms'):
        value = parse_span_ms(time_window_logic.get(key))
        if value is None:
            out.append(_diag(f'time_window_logic.{key}', 'invalid_format', f'{key} must be a positive whole number of milliseconds'))
        elif value is not _ABSENT:
            parsed[key] = value
    span, gap = parsed.get('max_total_span_ms'), parsed.get('max_inter_step_gap_ms')
    if span and gap and gap > span:
        out.append(_diag('time_window_logic.max_inter_step_gap_ms', 'invalid_combination', 'max_inter_step_gap_ms cannot exceed max_total_span_ms'))
    return out


def check_span_conflicts(scalar_span_ms: Any, time_window_logic: Any, *, strict: bool = False) -> list[dict[str, str]]:
    """Report (never resolve) disagreement between the scalar and nested span values.

    ``strict`` is for final export only: a published artifact carries the scalar as
    ``max_total_span``, so cases where that value could differ from what the analyst authored
    become errors instead of warnings (legacy default 800 vs a different nested span; legacy
    default 800 with only an inter-step gap authored; gap larger than the scalar when there is no
    nested span). Generation keeps ``strict=False``: its specification reports the conflict to
    the model verbatim and never picks a side.
    """
    out: list[dict[str, str]] = []
    twl = time_window_logic if isinstance(time_window_logic, dict) else {}
    scalar = parse_span_ms(scalar_span_ms)
    nested_span = parse_span_ms(twl.get('max_total_span_ms'))
    nested_gap = parse_span_ms(twl.get('max_inter_step_gap_ms'))
    if scalar is None or scalar is _ABSENT:
        scalar = None
    if nested_span is None or nested_span is _ABSENT:
        nested_span = None
    if nested_gap is None or nested_gap is _ABSENT:
        nested_gap = None
    is_sequence = twl.get('window_type') == 'sequence_window'

    if scalar and nested_span and scalar != nested_span:
        if scalar == LEGACY_DEFAULT_SPAN_MS and strict:
            out.append(_diag(
                'max_total_span_ms', 'span_default_conflict',
                f'Draft span field is {scalar} ms (the legacy default, not evidence of intent) and time_window_logic.max_total_span_ms is {nested_span} ms. '
                'Export would publish max_total_span from the draft field, which may not be the bound you authored. '
                'Set both to the intended value (or clear the draft field to a deliberate value) before export.'))
        elif scalar == LEGACY_DEFAULT_SPAN_MS:
            out.append(_diag(
                'max_total_span_ms', 'span_default_unconfirmed',
                f'Draft span field is {scalar} ms (the legacy default) and time_window_logic.max_total_span_ms is {nested_span} ms. '
                'Both are exported unchanged; confirm which one is intended.', 'warning'))
        else:
            out.append(_diag(
                'max_total_span_ms', 'span_conflict',
                f'Draft span field is {scalar} ms but time_window_logic.max_total_span_ms is {nested_span} ms. '
                'Their equivalence is unconfirmed; make them equal or clear one before export.'))
    elif is_sequence and strict and scalar == LEGACY_DEFAULT_SPAN_MS and not nested_span and nested_gap:
        out.append(_diag(
            'max_total_span_ms', 'span_default_gap_only',
            f'Only an inter-step gap ({nested_gap} ms) is authored; the draft span is the legacy default 800 ms. '
            'Export would publish max_total_span: 800ms, a whole-chain bound nobody authored. Author time_window_logic.max_total_span_ms '
            'or set the draft span deliberately before export.'))
    elif is_sequence and scalar == LEGACY_DEFAULT_SPAN_MS and not nested_span:
        out.append(_diag(
            'max_total_span_ms', 'span_default_unconfirmed',
            'Draft span is the legacy default 800 ms and no nested span is set; it is exported as max_total_span without confirmation of intent.', 'warning'))
    if strict and nested_gap and not nested_span and scalar and nested_gap > scalar:
        out.append(_diag(
            'time_window_logic.max_inter_step_gap_ms', 'invalid_combination',
            f'max_inter_step_gap_ms ({nested_gap} ms) cannot exceed the exported max_total_span ({scalar} ms).'))
    elif is_sequence and nested_gap and not nested_span and not (strict and scalar == LEGACY_DEFAULT_SPAN_MS):
        out.append(_diag(
            'time_window_logic.max_inter_step_gap_ms', 'gap_without_span',
            'Only an inter-step gap is set in the model; the exported max_total_span comes from the separate draft span field, not from the gap.', 'warning'))
    return out


def check_chain(nodes: list[dict[str, Any]], edges: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """``nodes`` must be in export order. Node: id,label,node_type,node_config. Edge: source,target."""
    out: list[dict[str, str]] = []
    position = {}
    for idx, node in enumerate(nodes):
        node_id = str(node.get('id'))
        position[node_id] = idx
        ntype = str(node.get('node_type') or '').upper()
        label = node.get('label') or node_id
        path = f'nodes[{node_id}]'
        if ntype not in EXPORTABLE_NODE_TYPES:
            out.append(_diag(
                path, 'unsupported_node_type',
                f'{ntype} node "{label}" cannot be exported: VelocityDetection export would flatten it to a rule step and drop its configuration. '
                'Remove it or hand off through the reviewed Rule Hub path.'))
            continue
        config = node.get('node_config')
        if isinstance(config, dict) and any(k != 'type' for k in config):
            out.append(_diag(
                path, 'lossy_node_config',
                f'{ntype} node "{label}" has node_config that the export does not carry; remove it before export.'))
    for edge in edges or []:
        src, dst = str(edge.get('source')), str(edge.get('target'))
        if src not in position or dst not in position:
            continue
        if position[dst] != position[src] + 1:
            out.append(_diag(
                f'edges[{src}->{dst}]', 'unsupported_graph_edge',
                'Edge is not a link between consecutive steps; export keeps step order only and would silently flatten branching, skipping or backward edges.'))
    return out


def preflight(*, nodes: list[dict[str, Any]], edges: list[dict[str, Any]] | None,
              scalar_span_ms: Any, time_window_logic: Any) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return (errors, warnings)."""
    diags = check_chain(nodes, edges) + check_nested_timing(time_window_logic) + check_span_conflicts(scalar_span_ms, time_window_logic, strict=True)
    return ([d for d in diags if d['severity'] == 'error'], [d for d in diags if d['severity'] == 'warning'])
