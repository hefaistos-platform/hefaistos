/**
 * Pure helpers for editing an existing FEATURE / DECISION node in place through
 * the existing UpdateMveNode mutation. Only the edited fields are written, on top
 * of the current server node_config, so unexposed keys survive. criteria,
 * position, bindings and step order are never sent.
 */
import { deepEqual } from './mveDraftPayload';

export type EditableNode = {
  id: string;
  nodeType: string;
  label?: string | null;
  nodeConfig?: Record<string, any> | null;
};

type Spec = { field: string; key: string; required: boolean };

const SPECS: Record<string, Spec[]> = {
  FEATURE: [
    { field: 'featureType', key: 'feature_type', required: true },
    { field: 'featureOutputField', key: 'output_field', required: true },
    { field: 'featureFormula', key: 'formula', required: false },
  ],
  DECISION: [
    { field: 'decisionRecommendation', key: 'downstream_recommendation', required: true },
    { field: 'decisionThresholdLogic', key: 'threshold_logic', required: false },
  ],
};

export const isEditableNodeType = (nodeType: string): boolean => nodeType in SPECS;

const asConfig = (value: unknown): Record<string, any> =>
  value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, any>) : {};

export const nodeToEditValues = (node: EditableNode): Record<string, string> => {
  const config = asConfig(node.nodeConfig);
  const out: Record<string, string> = { label: node.label || '' };
  (SPECS[node.nodeType] || []).forEach((spec) => {
    const raw = config[spec.key];
    out[spec.field] = typeof raw === 'string' ? raw : raw == null ? '' : String(raw);
  });
  return out;
};

export type NodeUpdate = {
  variables: { label?: string; nodeConfig?: Record<string, any> };
  conflicts: string[];
  errors: string[];
};

export const buildNodeUpdate = (args: {
  edited: Set<string>;
  values: Record<string, any>;
  base: EditableNode;
  fresh: EditableNode;
}): NodeUpdate => {
  const { edited, values, base, fresh } = args;
  const result: NodeUpdate = { variables: {}, conflicts: [], errors: [] };
  const specs = SPECS[base.nodeType] || [];
  const baseConfig = asConfig(base.nodeConfig);
  const freshConfig = asConfig(fresh.nodeConfig);

  if (edited.has('label')) {
    const next = String(values.label ?? '').trim();
    const freshLabel = (fresh.label || '').trim();
    if (next !== freshLabel) {
      if (freshLabel !== (base.label || '').trim()) result.conflicts.push('label');
      else result.variables.label = next;
    }
  }

  const nextConfig: Record<string, any> = { ...freshConfig };
  let configChanged = false;
  specs.forEach((spec) => {
    if (!edited.has(spec.field)) return;
    const next = String(values[spec.field] ?? '').trim();
    if (spec.required && !next) {
      result.errors.push(spec.field);
      return;
    }
    const freshValue = freshConfig[spec.key];
    if (freshValue === next || (freshValue === undefined && next === '' && !spec.required)) return;
    if (!deepEqual(freshValue, baseConfig[spec.key])) {
      result.conflicts.push(spec.field);
      return;
    }
    nextConfig[spec.key] = next;
    configChanged = true;
  });
  if (result.errors.length) return { variables: {}, conflicts: result.conflicts, errors: result.errors };
  if (configChanged) result.variables.nodeConfig = nextConfig;
  if (result.conflicts.length) return { ...result, variables: {} };
  return result;
};
