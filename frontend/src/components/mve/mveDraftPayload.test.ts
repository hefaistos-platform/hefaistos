import {
  buildDraftUpdate,
  deepEqual,
  draftToFormValues,
  DraftJsonSnapshot,
  hasMissingRequiredBooleans,
  REQUIRED_BOOLEAN_FIELDS,
} from './mveDraftPayload';

// Synthetic fixture only: a fictional chain of ordered stages for one actor within
// 3000 ms, plus >= 4 distinct targets in a separate rolling window. The numbers
// are test values, not defaults.
const legacyDraft = (): DraftJsonSnapshot => ({
  name: 'Synthetic chain',
  anchorEntity: 'user.name',
  maxTotalSpanMs: 3000,
  analyticFamily: 'identity_fan_out',
  primaryMethodology: 'volumetric_de',
  behaviorObject: { actor_entity_type: 'user', action_family: 'auth', unexposed_note: { keep: true } },
  dimensions: { primary: ['cardinality'], secondary: [], rationale: 'r' },
  measurementModel: {
    counted_action: 'logon',
    aggregation_keys: ['user.name'],
    grouping_keys: ['user.name'],
    feature_set: ['distinct_targets'],
    min_distinct_targets: 4,
  },
  timeWindowLogic: {
    lookback_window: '14d',
    detection_window: '5m',
    window_type: 'rolling_window',
    event_time_field: '@timestamp',
    ordering_confidence: 'medium',
    envelope_window: '72h',
    sequence_gap_ms: 250,
    sequence_settings: { strict_order: true },
  },
  baselineStrategy: { baseline_required: true, baseline_types: ['self_baseline'], historical_period: '30d', guard: { x: 1 } },
  contextRisk: { expected_automation: 'low_expected', benign_overlaps: ['a', 'b'], extra: 1 },
  generationProfile: {
    selected_output_format: 'KQL',
    generation_mode: 'single_hardened_rule',
    hardening_options: { include_baseline_comparison: false, include_triage_evidence_fields: true, custom_flag: 'z' },
    grounding_inputs: { use_node_graph: true, use_dimensions: false },
    custom_section: { n: 1 },
  },
  downstreamHandoff: { save_to_rule_hub: true, target_workbench_id: 'wb-1', extra_handoff: 'q' },
});

const run = (edits: Record<string, unknown>, opts: { fresh?: DraftJsonSnapshot; base?: DraftJsonSnapshot } = {}) => {
  const base = opts.base ?? legacyDraft();
  const fresh = opts.fresh ?? legacyDraft();
  const values = { ...draftToFormValues(base), ...edits };
  return buildDraftUpdate({ edited: new Set(Object.keys(edits)), values, base, fresh });
};

describe('buildDraftUpdate', () => {
  test('no edits sends nothing', () => {
    const result = run({});
    expect(result.variables).toEqual({});
    expect(result.conflicts).toEqual([]);
  });

  test('editing one exposed field preserves unexposed keys and sends only that section', () => {
    const { variables } = run({ timeDetectionWindow: '10m' });
    expect(Object.keys(variables)).toEqual(['timeWindowLogic']);
    expect(variables.timeWindowLogic).toEqual({
      ...legacyDraft().timeWindowLogic,
      detection_window: '10m',
    });
    expect((variables.timeWindowLogic as any).sequence_gap_ms).toBe(250);
    expect((variables.timeWindowLogic as any).sequence_settings).toEqual({ strict_order: true });
  });

  test('cleared optional envelope window is removed and never resurrected', () => {
    const { variables } = run({ timeEnvelopeWindow: '  ' });
    const tw = variables.timeWindowLogic as Record<string, unknown>;
    expect('envelope_window' in tw).toBe(false);
    expect(tw.sequence_gap_ms).toBe(250);
  });

  test('cleared plain text field is written as empty string, not left at the old value', () => {
    const { variables } = run({ timeLookbackWindow: '' });
    expect((variables.timeWindowLogic as any).lookback_window).toBe('');
  });

  test('nested options merge explicitly and keep siblings and unlisted keys', () => {
    const { variables } = run({ hardeningIncludeBaselineComparison: true });
    expect(Object.keys(variables)).toEqual(['generationProfile']);
    const gp = variables.generationProfile as any;
    expect(gp.hardening_options).toEqual({
      include_baseline_comparison: true,
      include_triage_evidence_fields: true,
      custom_flag: 'z',
    });
    expect(gp.grounding_inputs).toEqual({ use_node_graph: true, use_dimensions: false });
    expect(gp.custom_section).toEqual({ n: 1 });
    expect(gp.selected_output_format).toBe('KQL');
  });

  test('absent keys that were not edited stay absent (no defaults materialised)', () => {
    const { variables } = run({ groundingUseContextRisk: false });
    const gi = (variables.generationProfile as any).grounding_inputs;
    expect(gi).toEqual({ use_node_graph: true, use_dimensions: false, use_context_risk: false });
    expect('use_behavior_object' in gi).toBe(false);
  });

  test('csv and line fields are parsed only when edited', () => {
    const { variables } = run({
      measurementAggregationKeysText: 'user.name, host.name',
      contextBenignOverlapsText: 'one\n\n two ',
    });
    expect((variables.measurementModel as any).aggregation_keys).toEqual(['user.name', 'host.name']);
    expect((variables.measurementModel as any).grouping_keys).toEqual(['user.name']);
    expect((variables.measurementModel as any).min_distinct_targets).toBe(4);
    expect((variables.contextRisk as any).benign_overlaps).toEqual(['one', 'two']);
    expect((variables.contextRisk as any).extra).toBe(1);
  });

  test('feature_set edit preserves legacy feature strings not in the picker', () => {
    const base = legacyDraft();
    base.measurementModel = { ...base.measurementModel, feature_set: ['legacy_custom_feature', 'event_count'] };
    const { variables } = run({ measurementFeatureSet: ['legacy_custom_feature', 'event_count', 'distinct_targets'] }, { base, fresh: base });
    expect((variables.measurementModel as any).feature_set).toEqual(['legacy_custom_feature', 'event_count', 'distinct_targets']);
  });

  test('scalar edits send only those scalars; invalid span is not sent', () => {
    expect(run({ name: 'Renamed' }).variables).toEqual({ name: 'Renamed' });
    expect(run({ maxTotalSpanMs: 3001 }).variables).toEqual({ maxTotalSpanMs: 3001 });
    expect(run({ maxTotalSpanMs: undefined }).variables).toEqual({});
    expect(run({ analyticFamily: undefined }).variables).toEqual({ analyticFamily: '' });
  });

  test('auto-filled target workbench is not persisted unless the user edited it', () => {
    const base = legacyDraft();
    base.downstreamHandoff = { save_to_rule_hub: true };
    const values = { ...draftToFormValues(base), handoffTargetWorkbenchId: 'auto-picked' };
    const res = buildDraftUpdate({ edited: new Set(), values, base, fresh: base });
    expect(res.variables).toEqual({});
    const res2 = buildDraftUpdate({ edited: new Set(['handoffTargetWorkbenchId']), values, base, fresh: base });
    expect((res2.variables.downstreamHandoff as any).target_workbench_id).toBe('auto-picked');
  });

  test('newer server state of unedited keys is kept, not overwritten by the stale form', () => {
    const fresh = legacyDraft();
    fresh.timeWindowLogic = { ...fresh.timeWindowLogic, sequence_gap_ms: 999, ordering_confidence: 'high' };
    const { variables, conflicts } = run({ timeDetectionWindow: '10m' }, { fresh });
    expect(conflicts).toEqual([]);
    const tw = variables.timeWindowLogic as any;
    expect(tw.sequence_gap_ms).toBe(999);
    expect(tw.ordering_confidence).toBe('high');
    expect(tw.detection_window).toBe('10m');
  });

  test('edit of a key that changed on the server since load is reported as conflict and not sent', () => {
    const fresh = legacyDraft();
    fresh.timeWindowLogic = { ...fresh.timeWindowLogic, detection_window: '7m' };
    const res = run({ timeDetectionWindow: '10m', name: 'Renamed' }, { fresh });
    expect(res.conflicts).toEqual(['timeDetectionWindow']);
    expect(res.variables.timeWindowLogic).toBeUndefined();
    // unrelated, non-conflicting edit is still reported through variables
    expect(res.variables.name).toBe('Renamed');
  });

  test('scalar conflict is reported', () => {
    const fresh = legacyDraft();
    fresh.name = 'Changed elsewhere';
    const res = run({ name: 'Mine' }, { fresh });
    expect(res.conflicts).toEqual(['name']);
    expect(res.variables.name).toBeUndefined();
  });

  test('inputs are not mutated', () => {
    const base = legacyDraft();
    const fresh = legacyDraft();
    const snapshot = JSON.parse(JSON.stringify(fresh));
    run({ hardeningIncludeBaselineComparison: true, timeEnvelopeWindow: '' }, { base, fresh });
    expect(fresh).toEqual(snapshot);
    expect(base).toEqual(snapshot);
  });

  test('section identical to server after overlay is not sent', () => {
    const { variables } = run({ timeDetectionWindow: '5m' });
    expect(variables).toEqual({});
  });
});

describe('draftToFormValues / deepEqual', () => {
  test('maps legacy draft values with display defaults', () => {
    const v = draftToFormValues({ ...legacyDraft(), generationProfile: {}, downstreamHandoff: {} } as DraftJsonSnapshot);
    expect(v.groundingUseNodeGraph).toBe(true);
    expect(v.handoffSaveToRuleHub).toBe(true);
    expect(v.hardeningIncludeBaselineComparison).toBe(false);
    expect(v.primaryMethodology).toBe('volumetric_de');
  });
  test('deepEqual', () => {
    expect(deepEqual({ a: [1, { b: 2 }] }, { a: [1, { b: 2 }] })).toBe(true);
    expect(deepEqual({ a: 1 }, { a: 2 })).toBe(false);
    expect(deepEqual(undefined, undefined)).toBe(true);
  });
});

// Regression: drafts saved before the "write only edited fields" change have no explicit
// booleans, and GENERATION_READY validation requires every one to be a real boolean. The form
// shows display defaults for them, so an explicit Save must persist the missing ones - and only
// the missing ones.
describe('missing required booleans on incomplete drafts', () => {
  const incomplete = (): DraftJsonSnapshot => ({
    ...legacyDraft(),
    baselineStrategy: { baseline_types: ['self_baseline'] },
    generationProfile: { selected_output_format: 'KQL', generation_mode: 'single_hardened_rule', custom_section: { n: 1 } },
    downstreamHandoff: { target_workbench_id: 'wb-1', extra_handoff: 'q' },
  });
  const fill = (draft: DraftJsonSnapshot, edits: Record<string, unknown> = {}) => {
    const values = { ...draftToFormValues(draft), ...edits };
    return buildDraftUpdate({ edited: new Set(Object.keys(edits)), values, base: draft, fresh: draft, fillMissingBooleans: true });
  };

  test('the required set matches the backend validator list (no auto_open_target_workbench)', () => {
    expect(REQUIRED_BOOLEAN_FIELDS.size).toBe(1 + 5 + 7 + 4);
    expect(REQUIRED_BOOLEAN_FIELDS.has('handoffAutoOpenTargetWorkbench')).toBe(false);
    expect(REQUIRED_BOOLEAN_FIELDS.has('baselineRequired')).toBe(true);
  });

  test('flag is opt-in: without it nothing is added', () => {
    const d = incomplete();
    const r = buildDraftUpdate({ edited: new Set(), values: draftToFormValues(d), base: d, fresh: d });
    expect(r.variables).toEqual({});
  });

  test('missing booleans are written with the values the form displays, in every section', () => {
    const { variables, conflicts } = fill(incomplete());
    expect(conflicts).toEqual([]);
    expect((variables.baselineStrategy as any).baseline_required).toBe(false);
    const gp = variables.generationProfile as any;
    expect(gp.hardening_options).toEqual({
      include_benign_overlap_handling: false,
      include_baseline_comparison: false,
      include_triage_evidence_fields: false,
      include_deception_confidence_logic: false,
      include_threshold_rationale_comments: false,
    });
    expect(Object.values(gp.grounding_inputs).every((v) => v === true)).toBe(true);
    expect(Object.keys(gp.grounding_inputs)).toHaveLength(7);
    const h = variables.downstreamHandoff as any;
    expect(h).toMatchObject({ open_in_monaco_editor: true, save_to_rule_hub: true, generate_opentide_yaml: true, append_to_workbench: false });
    expect('auto_open_target_workbench' in h).toBe(false);
  });

  test('existing data is untouched: unexposed keys, other values and sections stay as on the server', () => {
    const { variables } = fill(incomplete());
    expect((variables.baselineStrategy as any).baseline_types).toEqual(['self_baseline']);
    expect((variables.generationProfile as any).custom_section).toEqual({ n: 1 });
    expect((variables.generationProfile as any).generation_mode).toBe('single_hardened_rule');
    expect((variables.downstreamHandoff as any).extra_handoff).toBe('q');
    expect((variables.downstreamHandoff as any).target_workbench_id).toBe('wb-1');
    expect(Object.keys(variables).sort()).toEqual(['baselineStrategy', 'downstreamHandoff', 'generationProfile']);
  });

  test('explicit booleans are never reset, including false on a default-true field and true on a default-false field', () => {
    const d = incomplete();
    d.generationProfile = { ...d.generationProfile, grounding_inputs: { use_node_graph: false }, hardening_options: { include_baseline_comparison: true } };
    d.downstreamHandoff = { ...d.downstreamHandoff, save_to_rule_hub: false };
    const { variables } = fill(d);
    const gp = variables.generationProfile as any;
    expect(gp.grounding_inputs.use_node_graph).toBe(false);
    expect(gp.hardening_options.include_baseline_comparison).toBe(true);
    expect(gp.grounding_inputs.use_dimensions).toBe(true);
    expect((variables.downstreamHandoff as any).save_to_rule_hub).toBe(false);
  });

  test('a null value counts as missing, a non-boolean value is left alone', () => {
    const d = incomplete();
    d.baselineStrategy = { baseline_required: null as any };
    d.downstreamHandoff = { open_in_monaco_editor: 'yes' as any };
    const { variables } = fill(d);
    expect((variables.baselineStrategy as any).baseline_required).toBe(false);
    expect((variables.downstreamHandoff as any).open_in_monaco_editor).toBe('yes');
  });

  test('a user edit wins over the fill, and the fill takes the toggled value', () => {
    const { variables } = fill(incomplete(), { baselineRequired: true, groundingUseNodeGraph: false });
    expect((variables.baselineStrategy as any).baseline_required).toBe(true);
    expect((variables.generationProfile as any).grounding_inputs.use_node_graph).toBe(false);
  });

  test('fill does not hide a server-side conflict on an edited field', () => {
    const base = incomplete();
    const fresh = incomplete();
    fresh.timeWindowLogic = { ...fresh.timeWindowLogic, detection_window: '7m' };
    const values = { ...draftToFormValues(base), timeDetectionWindow: '10m' };
    const r = buildDraftUpdate({ edited: new Set(['timeDetectionWindow']), values, base, fresh, fillMissingBooleans: true });
    expect(r.conflicts).toEqual(['timeDetectionWindow']);
  });

  test('complete draft: nothing to fill', () => {
    const d = incomplete();
    d.baselineStrategy = { baseline_required: false };
    d.generationProfile = { hardening_options: {}, grounding_inputs: {} };
    d.downstreamHandoff = {};
    const full = fill(d).variables;
    const merged: DraftJsonSnapshot = { ...d, ...(full as any) };
    expect(hasMissingRequiredBooleans(merged)).toBe(false);
    expect(fill(merged).variables).toEqual({});
  });

  test('hasMissingRequiredBooleans reports incomplete and complete drafts', () => {
    expect(hasMissingRequiredBooleans(incomplete())).toBe(true);
    expect(hasMissingRequiredBooleans({})).toBe(true);
  });

  test('inputs are not mutated', () => {
    const d = incomplete();
    const snap = JSON.parse(JSON.stringify(d));
    fill(d);
    expect(d).toEqual(snap);
  });
});

test('nested timing keys can be inspected, edited, and cleared independently', () => {
  const base = legacyDraft();
  base.timeWindowLogic = { ...base.timeWindowLogic, max_total_span_ms: 3000, max_inter_step_gap_ms: 4000 };
  expect(draftToFormValues(base).timeNestedMaxTotalSpanMs).toBe(3000);
  expect(draftToFormValues(base).timeMaxInterStepGapMs).toBe(4000);
  const { variables } = run({ timeNestedMaxTotalSpanMs: '', timeMaxInterStepGapMs: '2000' }, { base, fresh: base });
  expect(variables.timeWindowLogic).toEqual({ ...legacyDraft().timeWindowLogic, max_inter_step_gap_ms: '2000' });
});
