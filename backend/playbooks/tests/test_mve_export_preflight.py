"""Dependency-free tests for MVE export preflight and sequence-timing diagnostics.

All fixtures are synthetic. Run: pytest backend/playbooks/tests/test_mve_export_preflight.py
"""
from __future__ import annotations

import importlib.util
import pathlib

_DIR = pathlib.Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _DIR / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pf = _load('mve_export_preflight')
cv = _load('mve_contract_validation')


def node(i, ntype='EVENT', config=None, label=None):
    return {'id': f'n{i}', 'label': label or f'step{i}', 'node_type': ntype, 'node_config': config or {}}


def codes(diags):
    return sorted(d['code'] for d in diags)


def run(nodes, edges=None, scalar=3000, twl=None):
    return pf.preflight(nodes=nodes, edges=edges, scalar_span_ms=scalar, time_window_logic=twl or {})


# ---- chain / lossy export -------------------------------------------------

def test_event_rule_chain_exports_clean():
    errors, warnings = run([node(1), node(2, 'RULE'), node(3)], [{'source': 'n1', 'target': 'n2'}, {'source': 'n2', 'target': 'n3'}])
    assert errors == [] and warnings == []


def test_legacy_event_with_only_type_config_is_allowed():
    assert run([node(1, config={'type': 'EVENT'})])[0] == []


def test_no_edges_is_allowed_legacy():
    assert run([node(1), node(2)], [])[0] == []


def test_feature_and_decision_nodes_block_export():
    nodes = [node(1), node(2, 'FEATURE', {'type': 'FEATURE', 'feature_type': 'distinct_targets', 'output_field': 'n', 'formula': 'dc(x)'}),
             node(3, 'DECISION', {'type': 'DECISION', 'threshold_logic': 'n >= 4'})]
    errors, _ = run(nodes)
    assert codes(errors) == ['unsupported_node_type'] * 2
    assert 'n2' in errors[0]['path'] and 'n3' in errors[1]['path']


def test_every_non_event_rule_type_blocks():
    for t in ('BASELINE', 'CONTEXT', 'DECEPTION', 'FEATURE', 'DECISION'):
        assert codes(run([node(1), node(2, t)])[0]) == ['unsupported_node_type'], t


def test_event_node_config_with_content_is_lossy():
    assert codes(run([node(1, config={'threshold': 4})])[0]) == ['lossy_node_config']


def test_branching_and_skip_and_backward_edges_block():
    nodes = [node(1), node(2), node(3)]
    for edges in ([{'source': 'n1', 'target': 'n3'}], [{'source': 'n2', 'target': 'n1'}],
                  [{'source': 'n1', 'target': 'n2'}, {'source': 'n1', 'target': 'n3'}]):
        assert 'unsupported_graph_edge' in codes(run(nodes, edges)[0])


def test_edges_to_unknown_nodes_ignored():
    assert run([node(1), node(2)], [{'source': 'zz', 'target': 'n1'}])[0] == []


# ---- timing ----------------------------------------------------------------

SEQ = {'window_type': 'sequence_window'}


def test_scalar_only_ok():
    assert run([node(1)], scalar=3000, twl=SEQ) == ([], [])


def test_nested_equal_to_scalar_ok():
    assert run([node(1)], scalar=3000, twl={**SEQ, 'max_total_span_ms': 3000}) == ([], [])


def test_nested_string_digits_equal_to_scalar_ok():
    assert run([node(1)], scalar=3000, twl={**SEQ, 'max_total_span_ms': '3000'}) == ([], [])


def test_conflict_is_error_and_values_not_rewritten():
    twl = {**SEQ, 'max_total_span_ms': 5000}
    errors, _ = run([node(1)], scalar=3000, twl=twl)
    assert codes(errors) == ['span_conflict']
    assert '3000' in errors[0]['message'] and '5000' in errors[0]['message']
    assert twl['max_total_span_ms'] == 5000


def test_legacy_default_800_with_conflicting_nested_span_is_an_error_for_export():
    errors, warnings = run([node(1)], scalar=800, twl={**SEQ, 'max_total_span_ms': 5000})
    assert codes(errors) == ['span_default_conflict'] and warnings == []
    assert '800' in errors[0]['message'] and '5000' in errors[0]['message']


def test_generation_helper_stays_warning_only_for_800_vs_nested():
    # Generation reports (never picks) the conflict in its spec text; only export escalates.
    diags = pf.check_span_conflicts(800, {**SEQ, 'max_total_span_ms': 5000})
    assert [(d['code'], d['severity']) for d in diags] == [('span_default_unconfirmed', 'warning')]


def test_default_800_with_gap_only_is_an_error_for_export():
    errors, _ = run([node(1)], scalar=800, twl={**SEQ, 'max_inter_step_gap_ms': 500})
    assert codes(errors) == ['span_default_gap_only']
    # the same shape with a non-default scalar remains a warning (analyst set that scalar)
    errors, warnings = run([node(1)], scalar=3000, twl={**SEQ, 'max_inter_step_gap_ms': 500})
    assert errors == [] and codes(warnings) == ['gap_without_span']


def test_gap_larger_than_scalar_without_nested_span_is_an_error():
    errors, _ = run([node(1)], scalar=3000, twl={**SEQ, 'max_inter_step_gap_ms': 4000})
    assert 'invalid_combination' in codes(errors)


def test_legacy_default_800_alone_warns_in_sequence_window():
    errors, warnings = run([node(1)], scalar=800, twl=SEQ)
    assert errors == [] and codes(warnings) == ['span_default_unconfirmed']


def test_gap_only_warns_and_scalar_is_not_substituted_for_gap():
    errors, warnings = run([node(1)], scalar=3000, twl={**SEQ, 'max_inter_step_gap_ms': 500})
    assert errors == [] and codes(warnings) == ['gap_without_span']


def test_gap_larger_than_nested_span_errors():
    errors, _ = run([node(1)], scalar=3000, twl={**SEQ, 'max_total_span_ms': 3000, 'max_inter_step_gap_ms': 4000})
    assert 'invalid_combination' in codes(errors)


def test_malformed_values_error():
    for bad in ('abc', -5, True, 1.5, [1]):
        errors, _ = run([node(1)], twl={**SEQ, 'max_total_span_ms': bad})
        assert 'invalid_format' in codes(errors), bad


def test_blank_and_zero_are_absent():
    for blank in (None, '', 0, '  '):
        assert run([node(1)], twl={**SEQ, 'max_total_span_ms': blank}) == ([], [])


def test_non_sequence_window_with_default_scalar_is_quiet():
    assert run([node(1)], scalar=800, twl={'window_type': 'rolling'}) == ([], [])


# ---- contract validator integration ---------------------------------------

def _errs(twl, stage='DRAFT'):
    errors = []
    cv.validate_time_window_logic(twl, stage, errors)
    return errors


def test_contract_reports_malformed_nested_span():
    assert [e['code'] for e in _errs({'max_total_span_ms': 'abc'})] == ['invalid_format']


def test_contract_legacy_nested_only_still_valid():
    twl = {'window_type': 'sequence_window', 'max_total_span_ms': 3000, 'lookback_window': '1h', 'detection_window': '5m',
           'event_time_field': '@timestamp', 'ordering_confidence': 'high'}
    assert _errs(twl, 'MODELED') == []


def test_contract_gap_only_still_valid():
    twl = {'window_type': 'sequence_window', 'max_inter_step_gap_ms': 500, 'lookback_window': '1h', 'detection_window': '5m',
           'event_time_field': '@timestamp', 'ordering_confidence': 'high'}
    assert _errs(twl, 'MODELED') == []


def test_envelope_absent_or_blank_unchanged():
    assert _errs({}) == [] and _errs({'envelope_window': ''}) == [] and _errs({'envelope_window': '  '}) == []


def test_envelope_requires_usable_detection_window():
    errs = _errs({'envelope_window': '1h'})
    assert [(e['path'], e['code']) for e in errs] == [('time_window_logic.detection_window', 'invalid_combination')]
    assert _errs({'envelope_window': '1h', 'detection_window': 'soon'})[0]['path'] == 'time_window_logic.detection_window'


def test_envelope_longer_than_detection_ok_and_shorter_rejected():
    assert _errs({'envelope_window': '1h', 'detection_window': '5m'}) == []
    assert _errs({'envelope_window': '5m', 'detection_window': '5m'})[0]['path'] == 'time_window_logic.envelope_window'
