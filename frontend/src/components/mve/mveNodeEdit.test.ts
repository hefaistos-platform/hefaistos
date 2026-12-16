import { buildNodeUpdate, isEditableNodeType, nodeToEditValues, EditableNode } from './mveNodeEdit';

const feature = (): EditableNode => ({
  id: 'n1',
  nodeType: 'FEATURE',
  label: 'Targets',
  nodeConfig: {
    type: 'FEATURE',
    feature_type: 'distinct_targets',
    output_field: 'target_breadth',
    formula: 'dcount(target)',
    unexposed: { keep: [1, 2] },
  },
});
const decision = (): EditableNode => ({
  id: 'n2',
  nodeType: 'DECISION',
  label: 'Decide',
  nodeConfig: {
    type: 'DECISION',
    downstream_recommendation: 'review_only',
    threshold_logic: 'target_breadth >= 4',
    note: 'x',
  },
});

describe('node edit helpers', () => {
  test('only FEATURE and DECISION are editable here', () => {
    expect(isEditableNodeType('FEATURE')).toBe(true);
    expect(isEditableNodeType('DECISION')).toBe(true);
    ['EVENT', 'RULE', 'BASELINE', 'CONTEXT', 'DECEPTION'].forEach((t) => expect(isEditableNodeType(t)).toBe(false));
  });

  test('loads existing values for the form', () => {
    expect(nodeToEditValues(feature())).toEqual({
      label: 'Targets',
      featureType: 'distinct_targets',
      featureOutputField: 'target_breadth',
      featureFormula: 'dcount(target)',
    });
    expect(nodeToEditValues(decision())).toEqual({
      label: 'Decide',
      decisionRecommendation: 'review_only',
      decisionThresholdLogic: 'target_breadth >= 4',
    });
  });

  test('threshold edit sends only nodeConfig with unexposed keys preserved; no label/criteria/position', () => {
    const base = decision();
    const res = buildNodeUpdate({
      edited: new Set(['decisionThresholdLogic']),
      values: { ...nodeToEditValues(base), decisionThresholdLogic: 'target_breadth >= 5' },
      base,
      fresh: base,
    });
    expect(res.conflicts).toEqual([]);
    expect(res.variables).toEqual({
      nodeConfig: { type: 'DECISION', downstream_recommendation: 'review_only', threshold_logic: 'target_breadth >= 5', note: 'x' },
    });
  });

  test('formula edit on feature preserves exact other fields', () => {
    const base = feature();
    const res = buildNodeUpdate({
      edited: new Set(['featureFormula', 'label']),
      values: { ...nodeToEditValues(base), featureFormula: 'dcount(target) by actor', label: 'Breadth' },
      base,
      fresh: base,
    });
    expect(res.variables.label).toBe('Breadth');
    expect(res.variables.nodeConfig).toEqual({ ...base.nodeConfig, formula: 'dcount(target) by actor' });
  });

  test('cleared optional formula is written as empty and not resurrected', () => {
    const base = feature();
    const res = buildNodeUpdate({
      edited: new Set(['featureFormula']),
      values: { ...nodeToEditValues(base), featureFormula: '  ' },
      base,
      fresh: base,
    });
    expect((res.variables.nodeConfig as any).formula).toBe('');
  });

  test('no edits sends nothing; unchanged value sends nothing', () => {
    const base = feature();
    expect(buildNodeUpdate({ edited: new Set(), values: nodeToEditValues(base), base, fresh: base }).variables).toEqual({});
    expect(buildNodeUpdate({ edited: new Set(['featureFormula']), values: nodeToEditValues(base), base, fresh: base }).variables).toEqual({});
  });

  test('legacy node with incomplete/malformed config: edit adds only the edited key', () => {
    const base: EditableNode = { id: 'n3', nodeType: 'DECISION', label: '', nodeConfig: null as any };
    const res = buildNodeUpdate({
      edited: new Set(['decisionThresholdLogic']),
      values: { label: '', decisionRecommendation: '', decisionThresholdLogic: 't' },
      base,
      fresh: base,
    });
    expect(res.variables).toEqual({ nodeConfig: { threshold_logic: 't' } });
    const odd: EditableNode = { id: 'n4', nodeType: 'FEATURE', label: '', nodeConfig: 'oops' as any };
    expect(
      buildNodeUpdate({ edited: new Set(['featureFormula']), values: { featureFormula: 'f' }, base: odd, fresh: odd }).variables,
    ).toEqual({ nodeConfig: { formula: 'f' } });
  });

  test('newer server config is kept for unedited keys; edited key changed on server is a conflict', () => {
    const base = decision();
    const fresh = decision();
    fresh.nodeConfig = { ...fresh.nodeConfig, note: 'newer', downstream_recommendation: 'save_rule' };
    const ok = buildNodeUpdate({
      edited: new Set(['decisionThresholdLogic']),
      values: { ...nodeToEditValues(base), decisionThresholdLogic: 'z' },
      base,
      fresh,
    });
    expect((ok.variables.nodeConfig as any).note).toBe('newer');
    expect((ok.variables.nodeConfig as any).downstream_recommendation).toBe('save_rule');

    const fresh2 = decision();
    fresh2.nodeConfig = { ...fresh2.nodeConfig, threshold_logic: 'someone else' };
    const bad = buildNodeUpdate({
      edited: new Set(['decisionThresholdLogic']),
      values: { ...nodeToEditValues(base), decisionThresholdLogic: 'z' },
      base,
      fresh: fresh2,
    });
    expect(bad.conflicts).toEqual(['decisionThresholdLogic']);
    expect(bad.variables).toEqual({});
  });

  test('required fields cannot be saved empty', () => {
    const base = feature();
    const res = buildNodeUpdate({
      edited: new Set(['featureType']),
      values: { ...nodeToEditValues(base), featureType: ' ' },
      base,
      fresh: base,
    });
    expect(res.errors).toEqual(['featureType']);
    expect(res.variables).toEqual({});
  });

  test('does not mutate inputs', () => {
    const base = feature();
    const copy = JSON.parse(JSON.stringify(base));
    buildNodeUpdate({ edited: new Set(['featureFormula']), values: { ...nodeToEditValues(base), featureFormula: 'x' }, base, fresh: base });
    expect(base).toEqual(copy);
  });
});
