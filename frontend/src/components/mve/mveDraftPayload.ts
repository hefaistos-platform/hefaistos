/**
 * Pure helpers that turn MVE constraint-form edits into GraphQL variables.
 *
 * Contract (see MveWorkbenchTab.handleSaveConstraints):
 *  - Only fields the user actually edited are written. Everything else in a
 *    section (unexposed keys, nested settings, absent optional keys) is carried
 *    over from the *current server copy* ("fresh"), never rebuilt from the form.
 *  - A cleared optional value is removed (envelope_window) or written as an
 *    explicit empty value (all other fields, matching the historic behaviour);
 *    it is never silently restored from an older copy.
 *  - If an edited field changed on the server after the form was loaded, it is
 *    reported as a conflict and not sent.
 *
 * The server mutation still replaces a whole JSON section, so a write that lands
 * between the "fresh" read and the mutation can still be lost; closing that gap
 * needs a server-side scoped update or an expected-updatedAt check.
 */

export type JsonObject = Record<string, any>;

export type DraftJsonSnapshot = {
  name?: string;
  anchorEntity?: string;
  maxTotalSpanMs?: number;
  analyticFamily?: string | null;
  primaryMethodology?: string | null;
  behaviorObject?: JsonObject | null;
  dimensions?: JsonObject | null;
  measurementModel?: JsonObject | null;
  timeWindowLogic?: JsonObject | null;
  baselineStrategy?: JsonObject | null;
  contextRisk?: JsonObject | null;
  generationProfile?: JsonObject | null;
  downstreamHandoff?: JsonObject | null;
};

type Kind = 'string' | 'optionalString' | 'csv' | 'lines' | 'stringArray' | 'bool' | 'nullableString';
type SectionName =
  | 'behaviorObject'
  | 'dimensions'
  | 'measurementModel'
  | 'timeWindowLogic'
  | 'baselineStrategy'
  | 'contextRisk'
  | 'generationProfile'
  | 'downstreamHandoff';

type FieldSpec = { field: string; section: SectionName; path: string[]; kind: Kind; defaultTrue?: boolean };

const f = (field: string, section: SectionName, path: string[], kind: Kind, defaultTrue = false): FieldSpec => ({
  field,
  section,
  path,
  kind,
  defaultTrue,
});

export const SECTION_FIELDS: FieldSpec[] = [
  f('behaviorActorEntityType', 'behaviorObject', ['actor_entity_type'], 'string'),
  f('behaviorActionFamily', 'behaviorObject', ['action_family'], 'string'),
  f('behaviorTargetEntityType', 'behaviorObject', ['target_entity_type'], 'string'),
  f('behaviorChannel', 'behaviorObject', ['channel'], 'string'),
  f('behaviorDetectionObjective', 'behaviorObject', ['detection_objective'], 'string'),
  f('behaviorCanonicalSentence', 'behaviorObject', ['canonical_sentence'], 'string'),
  f('dimensionsPrimary', 'dimensions', ['primary'], 'stringArray'),
  f('dimensionsSecondary', 'dimensions', ['secondary'], 'stringArray'),
  f('dimensionsRationale', 'dimensions', ['rationale'], 'string'),
  f('measurementCountedAction', 'measurementModel', ['counted_action'], 'string'),
  f('measurementAggregationKeysText', 'measurementModel', ['aggregation_keys'], 'csv'),
  f('measurementGroupingKeysText', 'measurementModel', ['grouping_keys'], 'csv'),
  f('measurementFeatureSet', 'measurementModel', ['feature_set'], 'stringArray'),
  f('timeLookbackWindow', 'timeWindowLogic', ['lookback_window'], 'string'),
  f('timeDetectionWindow', 'timeWindowLogic', ['detection_window'], 'string'),
  f('timeWindowType', 'timeWindowLogic', ['window_type'], 'string'),
  f('timeEventField', 'timeWindowLogic', ['event_time_field'], 'string'),
  f('timeOrderingConfidence', 'timeWindowLogic', ['ordering_confidence'], 'string'),
  f('timeEnvelopeWindow', 'timeWindowLogic', ['envelope_window'], 'optionalString'),
  f('timeNestedMaxTotalSpanMs', 'timeWindowLogic', ['max_total_span_ms'], 'optionalString'),
  f('timeMaxInterStepGapMs', 'timeWindowLogic', ['max_inter_step_gap_ms'], 'optionalString'),
  f('baselineRequired', 'baselineStrategy', ['baseline_required'], 'bool'),
  f('baselineTypes', 'baselineStrategy', ['baseline_types'], 'stringArray'),
  f('baselineHistoricalPeriod', 'baselineStrategy', ['historical_period'], 'string'),
  f('contextExpectedAutomation', 'contextRisk', ['expected_automation'], 'string'),
  f('contextBenignOverlapsText', 'contextRisk', ['benign_overlaps'], 'lines'),
  f('generationOutputFormat', 'generationProfile', ['selected_output_format'], 'string'),
  f('generationMode', 'generationProfile', ['generation_mode'], 'string'),
  f('hardeningIncludeBenignOverlapHandling', 'generationProfile', ['hardening_options', 'include_benign_overlap_handling'], 'bool'),
  f('hardeningIncludeBaselineComparison', 'generationProfile', ['hardening_options', 'include_baseline_comparison'], 'bool'),
  f('hardeningIncludeTriageEvidenceFields', 'generationProfile', ['hardening_options', 'include_triage_evidence_fields'], 'bool'),
  f('hardeningIncludeDeceptionConfidenceLogic', 'generationProfile', ['hardening_options', 'include_deception_confidence_logic'], 'bool'),
  f('hardeningIncludeThresholdRationaleComments', 'generationProfile', ['hardening_options', 'include_threshold_rationale_comments'], 'bool'),
  f('groundingUseBehaviorObject', 'generationProfile', ['grounding_inputs', 'use_behavior_object'], 'bool', true),
  f('groundingUseDimensions', 'generationProfile', ['grounding_inputs', 'use_dimensions'], 'bool', true),
  f('groundingUseMeasurementModel', 'generationProfile', ['grounding_inputs', 'use_measurement_model'], 'bool', true),
  f('groundingUseTimeWindowLogic', 'generationProfile', ['grounding_inputs', 'use_time_window_logic'], 'bool', true),
  f('groundingUseBaselineStrategy', 'generationProfile', ['grounding_inputs', 'use_baseline_strategy'], 'bool', true),
  f('groundingUseContextRisk', 'generationProfile', ['grounding_inputs', 'use_context_risk'], 'bool', true),
  f('groundingUseNodeGraph', 'generationProfile', ['grounding_inputs', 'use_node_graph'], 'bool', true),
  f('handoffOpenInMonacoEditor', 'downstreamHandoff', ['open_in_monaco_editor'], 'bool', true),
  f('handoffSaveToRuleHub', 'downstreamHandoff', ['save_to_rule_hub'], 'bool', true),
  f('handoffGenerateOpentideYaml', 'downstreamHandoff', ['generate_opentide_yaml'], 'bool', true),
  f('handoffAppendToWorkbench', 'downstreamHandoff', ['append_to_workbench'], 'bool'),
  f('handoffAutoOpenTargetWorkbench', 'downstreamHandoff', ['auto_open_target_workbench'], 'bool'),
  f('handoffTargetWorkbenchId', 'downstreamHandoff', ['target_workbench_id'], 'nullableString'),
];

/**
 * Booleans the backend validator requires to be explicit (`isinstance(x, bool)`) from
 * GENERATION_READY on: baseline_required, 5 hardening options, 7 grounding inputs and 4 handoff
 * flags. auto_open_target_workbench is a UI preference, not validated, so it is not listed.
 */
export const REQUIRED_BOOLEAN_FIELDS: ReadonlySet<string> = new Set([
  'baselineRequired',
  'hardeningIncludeBenignOverlapHandling',
  'hardeningIncludeBaselineComparison',
  'hardeningIncludeTriageEvidenceFields',
  'hardeningIncludeDeceptionConfidenceLogic',
  'hardeningIncludeThresholdRationaleComments',
  'groundingUseBehaviorObject',
  'groundingUseDimensions',
  'groundingUseMeasurementModel',
  'groundingUseTimeWindowLogic',
  'groundingUseBaselineStrategy',
  'groundingUseContextRisk',
  'groundingUseNodeGraph',
  'handoffOpenInMonacoEditor',
  'handoffSaveToRuleHub',
  'handoffGenerateOpentideYaml',
  'handoffAppendToWorkbench',
]);

const REQUIRED_BOOLEAN_SPECS = SECTION_FIELDS.filter((spec) => REQUIRED_BOOLEAN_FIELDS.has(spec.field));
const isAbsent = (value: unknown) => value === undefined || value === null;

/** True when a required boolean is absent (undefined/null). Non-boolean junk is not "absent". */
export const hasMissingRequiredBooleans = (draft: DraftJsonSnapshot): boolean =>
  REQUIRED_BOOLEAN_SPECS.some((spec) => isAbsent(getIn(((draft as JsonObject)[spec.section] as JsonObject) || {}, spec.path)));

const SECTIONS: SectionName[] = [
  'behaviorObject',
  'dimensions',
  'measurementModel',
  'timeWindowLogic',
  'baselineStrategy',
  'contextRisk',
  'generationProfile',
  'downstreamHandoff',
];

export const deepEqual = (a: unknown, b: unknown): boolean => {
  if (a === b) return true;
  if (typeof a !== typeof b || a === null || b === null || typeof a !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((item, idx) => deepEqual(item, b[idx]));
  }
  const ak = Object.keys(a as JsonObject);
  const bk = Object.keys(b as JsonObject);
  return ak.length === bk.length && ak.every((key) => key in (b as JsonObject) && deepEqual((a as JsonObject)[key], (b as JsonObject)[key]));
};

const clone = <T,>(value: T): T => (value === undefined ? value : JSON.parse(JSON.stringify(value)));

const getIn = (obj: JsonObject | null | undefined, path: string[]): any =>
  path.reduce((acc: any, key) => (acc && typeof acc === 'object' ? acc[key] : undefined), obj);

const setIn = (obj: JsonObject, path: string[], value: unknown): void => {
  let cursor = obj;
  path.slice(0, -1).forEach((key) => {
    if (!cursor[key] || typeof cursor[key] !== 'object' || Array.isArray(cursor[key])) cursor[key] = {};
    cursor = cursor[key];
  });
  cursor[path[path.length - 1]] = value;
};

const deleteIn = (obj: JsonObject, path: string[]): void => {
  let cursor: any = obj;
  for (const key of path.slice(0, -1)) {
    cursor = cursor && typeof cursor === 'object' ? cursor[key] : undefined;
  }
  if (cursor && typeof cursor === 'object') delete cursor[path[path.length - 1]];
};

const splitCsv = (value?: string) => (value || '').split(',').map((item) => item.trim()).filter(Boolean);
const splitLines = (value?: string) => (value || '').split(/\r?\n/).map((item) => item.trim()).filter(Boolean);

const toJsonValue = (kind: Kind, value: any): { remove: boolean; value?: unknown } => {
  switch (kind) {
    case 'string':
      return { remove: false, value: value || '' };
    case 'optionalString': {
      const trimmed = String(value || '').trim();
      return trimmed ? { remove: false, value: trimmed } : { remove: true };
    }
    case 'nullableString':
      return { remove: false, value: value || null };
    case 'csv':
      return { remove: false, value: splitCsv(value) };
    case 'lines':
      return { remove: false, value: splitLines(value) };
    case 'stringArray':
      return { remove: false, value: Array.isArray(value) ? value : [] };
    case 'bool':
      return { remove: false, value: Boolean(value) };
    default:
      return { remove: false, value };
  }
};

/** Form values for a loaded draft; display defaults mirror what the form has always shown. */
export const draftToFormValues = (draft: DraftJsonSnapshot): JsonObject => {
  const out: JsonObject = {
    name: draft.name,
    anchorEntity: draft.anchorEntity,
    maxTotalSpanMs: draft.maxTotalSpanMs,
    analyticFamily: draft.analyticFamily || '',
    primaryMethodology: draft.primaryMethodology || 'volumetric_de',
  };
  SECTION_FIELDS.forEach((spec) => {
    const raw = getIn((draft as JsonObject)[spec.section] || {}, spec.path);
    switch (spec.kind) {
      case 'csv':
        out[spec.field] = Array.isArray(raw) ? raw.join(', ') : '';
        break;
      case 'lines':
        out[spec.field] = Array.isArray(raw) ? raw.join('\n') : '';
        break;
      case 'stringArray':
        out[spec.field] = Array.isArray(raw) ? raw : [];
        break;
      case 'bool':
        out[spec.field] = spec.defaultTrue ? raw ?? true : Boolean(raw);
        break;
      default:
        out[spec.field] = raw || '';
    }
  });
  const gp = draft.generationProfile || {};
  out.generationOutputFormat = gp.selected_output_format || 'KQL';
  out.generationMode = gp.generation_mode || 'single_hardened_rule';
  return out;
};

export type DraftUpdate = { variables: Record<string, unknown>; conflicts: string[] };

const SCALARS: Array<{ field: string; prop: keyof DraftJsonSnapshot; norm: (v: any) => unknown; send: (v: any) => { ok: boolean; value?: unknown } }> = [
  { field: 'name', prop: 'name', norm: (v) => v, send: (v) => ({ ok: true, value: v }) },
  { field: 'anchorEntity', prop: 'anchorEntity', norm: (v) => v, send: (v) => ({ ok: true, value: v }) },
  {
    field: 'maxTotalSpanMs',
    prop: 'maxTotalSpanMs',
    norm: (v) => v,
    send: (v) => {
      const n = Number(v);
      return Number.isFinite(n) && v !== null && v !== undefined && v !== '' ? { ok: true, value: n } : { ok: false };
    },
  },
  // the server clears analytic_family on '' (null is ignored by the mutation)
  { field: 'analyticFamily', prop: 'analyticFamily', norm: (v) => v || '', send: (v) => ({ ok: true, value: v || '' }) },
  {
    field: 'primaryMethodology',
    prop: 'primaryMethodology',
    norm: (v) => v || 'volumetric_de',
    send: (v) => ({ ok: true, value: v || 'volumetric_de' }),
  },
];

export const buildDraftUpdate = (args: {
  edited: Set<string>;
  values: JsonObject;
  base: DraftJsonSnapshot;
  fresh: DraftJsonSnapshot;
  /**
   * On an explicit Save, also persist required booleans that are absent on the server, using the
   * value the form displays (the same value the form wrote before saves became edited-only).
   * Only absent keys are added; explicit values, other keys and non-boolean values are left alone.
   */
  fillMissingBooleans?: boolean;
}): DraftUpdate => {
  const { edited, values, base, fresh, fillMissingBooleans } = args;
  const variables: Record<string, unknown> = {};
  const conflicts: string[] = [];

  SCALARS.forEach((scalar) => {
    if (!edited.has(scalar.field)) return;
    const baseValue = scalar.norm((base as JsonObject)[scalar.prop]);
    const freshValue = scalar.norm((fresh as JsonObject)[scalar.prop]);
    const sent = scalar.send(values[scalar.field]);
    if (!sent.ok) return;
    if (deepEqual(freshValue, sent.value)) return;
    if (!deepEqual(freshValue, baseValue)) {
      conflicts.push(scalar.field);
      return;
    }
    variables[scalar.field] = sent.value;
  });

  SECTIONS.forEach((section) => {
    const specs = SECTION_FIELDS.filter((spec) => spec.section === section && edited.has(spec.field));
    if (!specs.length) return;
    const freshSection = (fresh as JsonObject)[section] || {};
    const baseSection = (base as JsonObject)[section] || {};
    const next = clone(freshSection) as JsonObject;
    let changed = false;
    specs.forEach((spec) => {
      const converted = toJsonValue(spec.kind, values[spec.field]);
      const freshValue = getIn(freshSection, spec.path);
      const alreadyThere = converted.remove ? freshValue === undefined : deepEqual(freshValue, converted.value);
      if (alreadyThere) return;
      if (!deepEqual(freshValue, getIn(baseSection, spec.path))) {
        conflicts.push(spec.field);
        return;
      }
      if (converted.remove) deleteIn(next, spec.path);
      else setIn(next, spec.path, converted.value);
      changed = true;
    });
    if (changed && !deepEqual(next, freshSection)) variables[section] = next;
  });

  if (fillMissingBooleans) {
    SECTIONS.forEach((section) => {
      const specs = REQUIRED_BOOLEAN_SPECS.filter((spec) => spec.section === section && !edited.has(spec.field));
      if (!specs.length) return;
      const freshSection = (fresh as JsonObject)[section] || {};
      const next = clone((variables[section] as JsonObject | undefined) ?? freshSection) as JsonObject;
      let filled = false;
      specs.forEach((spec) => {
        if (!isAbsent(getIn(freshSection, spec.path))) return;
        const shown = values[spec.field];
        setIn(next, spec.path, isAbsent(shown) ? Boolean(spec.defaultTrue) : Boolean(shown));
        filled = true;
      });
      if (filled) variables[section] = next;
    });
  }

  return { variables, conflicts };
};
