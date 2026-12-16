import {
  MVE_FEATURE_OPTIONS,
  featureSelectOptions,
  featureValues,
  describeFeature,
} from './mveFeatureOptions';

// The two pickers shipped before this change; stored values must keep working.
const PREVIOUS_SET_PICKER = [
  'event_count','distinct_targets','distinct_target_families','actions_per_minute','acceleration_between_windows','median_inter_arrival','min_inter_arrival','p10_inter_arrival','p90_inter_arrival','session_duration','chain_duration_seconds','active_window_count','first_seen_target_ratio','sensitive_target_ratio','retry_ratio','success_failure_ratio','distinct_tools','distinct_step_types','source_rarity','self_baseline_deviation','peer_baseline_deviation','sequence_compression_score','distinct_inputs_per_target','attempts_per_distinct_input','duplicate_request_ratio','range_coverage_ratio','sequentiality_score','distinct_destinations_per_principal','destination_novelty_rate','retry_variation_entropy','confidence_weighted_target_sensitivity',
];
const PREVIOUS_NODE_PICKER = [
  'event_count','distinct_targets','actions_per_minute','chain_duration_seconds','median_inter_arrival','source_rarity','self_baseline_deviation','peer_baseline_deviation','sequence_compression_score','distinct_inputs_per_target','attempts_per_distinct_input','duplicate_request_ratio','range_coverage_ratio','sequentiality_score','distinct_destinations_per_principal','destination_novelty_rate','retry_variation_entropy','confidence_weighted_target_sensitivity',
];

describe('shared feature picker definition', () => {
  test('has no duplicates', () => {
    const values = MVE_FEATURE_OPTIONS.map((o) => o.value);
    expect(new Set(values).size).toBe(values.length);
  });

  test('every previously offered value is still offered, in both pickers', () => {
    const set = featureValues('set');
    const node = featureValues('node');
    PREVIOUS_SET_PICKER.forEach((v) => expect(set).toContain(v));
    PREVIOUS_NODE_PICKER.forEach((v) => expect(node).toContain(v));
  });

  test('node picker is a subset of the feature-set picker', () => {
    const set = new Set(featureValues('set'));
    featureValues('node').forEach((v) => expect(set.has(v)).toBe(true));
  });

  test('only the genuine gap (inter-arrival CV) is added, with an explicit formula and unit', () => {
    const added = featureValues('set').filter((v) => !PREVIOUS_SET_PICKER.includes(v));
    expect(added).toEqual(['inter_arrival_cv']);
    const cv = describeFeature('inter_arrival_cv');
    expect(cv).toMatch(/standard deviation/i);
    expect(cv).toMatch(/mean/i);
    expect(cv).toMatch(/unitless/i);
    expect(featureValues('node')).toContain('inter_arrival_cv');
  });

  test('no unproven aliases: distinct_target_count / count-of-stages are not offered or mapped', () => {
    const all = featureValues('set');
    expect(all).not.toContain('distinct_target_count');
    expect(all).toContain('distinct_targets');
    expect(all).not.toContain('distinct_step_count');
    // a count of stage types is documented as a count, not as an ordered sequence
    expect(describeFeature('distinct_step_types')).toMatch(/\(count\)\. Not an ordered sequence/);
  });

  test('descriptions state unit or formula for the well-defined features', () => {
    expect(describeFeature('event_count')).toMatch(/count/i);
    expect(describeFeature('distinct_targets')).toMatch(/unique|distinct/i);
    expect(describeFeature('actions_per_minute')).toMatch(/minute/i);
    expect(describeFeature('chain_duration_seconds')).toMatch(/seconds/i);
  });

  test('legacy stored feature strings are kept as selectable options', () => {
    const options = featureSelectOptions('set', ['legacy_unknown_feature', 'event_count']);
    const values = options.map((o) => o.value);
    expect(values).toContain('legacy_unknown_feature');
    expect(values.filter((v) => v === 'event_count')).toHaveLength(1);
    const legacy = options.find((o) => o.value === 'legacy_unknown_feature');
    expect(legacy?.label).toMatch(/legacy_unknown_feature/);
    expect(legacy?.label).toMatch(/not in current list/i);
  });

  test('a single legacy value works for the node picker', () => {
    const options = featureSelectOptions('node', 'old_feature_name');
    expect(options.map((o) => o.value)).toContain('old_feature_name');
  });
});
