/**
 * Single definition for the MVE feature pickers (measurement-model feature set and
 * FEATURE node type). Values are free-form strings in the backend contract
 * (see test_feature_type_and_feature_set_are_free_form), so stored values that are
 * not listed here are kept and shown as legacy options instead of being dropped.
 *
 * Descriptions are given only where the name defines a unit/formula. Aliases are
 * intentionally NOT mapped (e.g. a scorer's `distinct_target_count` is not assumed
 * equal to `distinct_targets` until formula, grouping, unit and window are
 * confirmed).
 */
export type FeatureOption = { value: string; node: boolean; description?: string };

export const MVE_FEATURE_OPTIONS: FeatureOption[] = [
  { value: 'event_count', node: true, description: 'Number of matching events in the detection window (count).' },
  { value: 'distinct_targets', node: true, description: 'Number of unique target values in the detection window (count of distinct values of the target key).' },
  { value: 'distinct_target_families', node: false, description: 'Number of unique target families/types in the detection window (count).' },
  { value: 'actions_per_minute', node: true, description: 'Matching events divided by the window length in minutes (events per minute).' },
  { value: 'acceleration_between_windows', node: false },
  { value: 'median_inter_arrival', node: true, description: 'Median gap between consecutive events (state the time unit in the formula).' },
  { value: 'min_inter_arrival', node: false, description: 'Smallest gap between consecutive events (state the time unit in the formula).' },
  { value: 'p10_inter_arrival', node: false, description: '10th percentile of gaps between consecutive events (state the time unit in the formula).' },
  { value: 'p90_inter_arrival', node: false, description: '90th percentile of gaps between consecutive events (state the time unit in the formula).' },
  { value: 'inter_arrival_cv', node: true, description: 'Coefficient of variation of the gaps between consecutive events or stages: standard deviation of the gaps divided by their mean. Unitless (0 = perfectly regular spacing). Needs at least two gaps; state population vs sample standard deviation in the formula.' },
  { value: 'session_duration', node: false },
  { value: 'chain_duration_seconds', node: true, description: 'Time from the first to the last stage of the chain (seconds).' },
  { value: 'active_window_count', node: false },
  { value: 'first_seen_target_ratio', node: false },
  { value: 'sensitive_target_ratio', node: false },
  { value: 'retry_ratio', node: false },
  { value: 'success_failure_ratio', node: false },
  { value: 'distinct_tools', node: false },
  { value: 'distinct_step_types', node: false, description: 'Number of different stage types seen in the window (count). Not an ordered sequence.' },
  { value: 'source_rarity', node: true },
  { value: 'self_baseline_deviation', node: true },
  { value: 'peer_baseline_deviation', node: true },
  { value: 'sequence_compression_score', node: true },
  { value: 'distinct_inputs_per_target', node: true },
  { value: 'attempts_per_distinct_input', node: true },
  { value: 'duplicate_request_ratio', node: true },
  { value: 'range_coverage_ratio', node: true },
  { value: 'sequentiality_score', node: true },
  { value: 'distinct_destinations_per_principal', node: true },
  { value: 'destination_novelty_rate', node: true },
  { value: 'retry_variation_entropy', node: true },
  { value: 'confidence_weighted_target_sensitivity', node: true },
];

export const featureValues = (kind: 'set' | 'node'): string[] =>
  MVE_FEATURE_OPTIONS.filter((o) => kind === 'set' || o.node).map((o) => o.value);

export const describeFeature = (value: string): string =>
  MVE_FEATURE_OPTIONS.find((o) => o.value === value)?.description || '';

export type FeatureSelectOption = { value: string; label: string; title?: string };

export const featureSelectOptions = (kind: 'set' | 'node', current?: string | string[] | null): FeatureSelectOption[] => {
  const known = new Set(featureValues(kind));
  const options: FeatureSelectOption[] = MVE_FEATURE_OPTIONS.filter((o) => kind === 'set' || o.node).map((o) => ({
    value: o.value,
    label: o.value,
    ...(o.description ? { title: o.description } : {}),
  }));
  const stored = Array.isArray(current) ? current : current ? [current] : [];
  stored.forEach((value) => {
    if (value && !known.has(value)) {
      known.add(value);
      options.push({ value, label: `${value} (legacy, not in current list)` });
    }
  });
  return options;
};
