import React from 'react';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { message } from 'antd';
import MveWorkbenchTab from './MveWorkbenchTab';
import apolloClient from '../../apollo-client';

// ---- mocks ---------------------------------------------------------------------------
jest.mock('react-router-dom', () => ({ useNavigate: () => jest.fn() }));
jest.mock('../../apollo-client', () => ({ __esModule: true, default: { query: jest.fn() } }));
const mockEditorProps: any[] = [];
jest.mock('../DetectionRuleEditorModal', () => ({
  __esModule: true,
  default: (p: any) => {
    mockEditorProps.push(p);
    return null;
  },
}));
jest.mock('../playbook/ReviewWorkflow', () => ({ ReviewWorkflow: () => null }));
jest.mock('../ui/TlpBadge', () => ({ TlpBadge: () => null }));
jest.mock('../ui/TlpSelect', () => ({ TlpSelect: () => null }));
jest.mock('@xyflow/react', () => {
  const React = require('react');
  return {
    ReactFlow: ({ nodes, onNodeClick }: any) => (
      <div>
        {nodes.map((n: any) => (
          <button key={n.id} data-testid={`flow-node-${n.id}`} onClick={(e) => onNodeClick(e, n)}>
            node {n.id}
          </button>
        ))}
      </div>
    ),
    Background: () => null,
    Controls: () => null,
    addEdge: (c: any, e: any[]) => [...e, c],
    useNodesState: (init: any[]) => {
      const [v, set] = React.useState(init);
      return [v, set, jest.fn()];
    },
    useEdgesState: (init: any[]) => {
      const [v, set] = React.useState(init);
      return [v, set, jest.fn()];
    },
  };
});

const mockMutations: Record<string, jest.Mock> = {};
let mockDraft: any;
const mockRefetch = jest.fn().mockResolvedValue({});
jest.mock('@apollo/client/react', () => ({
  useQuery: (doc: any) => {
    const name = doc.definitions[0].name.value;
    if (name === 'GetMveDrafts') {
      return { data: { allMveDrafts: [{ id: 'd1', name: 'x', tlpClassification: 'CLEAR', status: 'DRAFT' }] }, loading: false, refetch: mockRefetch };
    }
    if (name === 'GetMveOptions') {
      return {
        data: { capabilityAbstractions: [], allDataSources: [], searchAllRules: [], allRuleRepositories: [], mveAppendTargets: [], me: { id: 'u', role: 'ADMIN' } },
        loading: false,
      };
    }
    if (name === 'GetMveDraft') return { data: { mveDraft: mockDraft }, loading: false, refetch: mockRefetch };
    return { data: undefined, loading: false, refetch: mockRefetch, stopPolling: jest.fn() };
  },
  useMutation: (doc: any) => {
    const name = doc.definitions[0].name.value;
    if (!mockMutations[name]) mockMutations[name] = jest.fn().mockResolvedValue({ data: {} });
    return [mockMutations[name], { loading: false }];
  },
}));

// ---- synthetic fixtures ------------------------------------------------------------------
const baseDraft = () => ({
  id: 'd1',
  name: 'Synthetic chain',
  tlpClassification: 'CLEAR',
  status: 'DRAFT',
  anchorEntity: 'user.name',
  maxTotalSpanMs: 3000,
  analyticFamily: 'identity_fan_out',
  primaryMethodology: 'volumetric_de',
  behaviorObject: {},
  dimensions: {},
  measurementModel: { feature_set: ['legacy_feature_x'], min_distinct_targets: 4 },
  timeWindowLogic: { detection_window: '5m', envelope_window: '72h', sequence_gap_ms: 250, sequence_settings: { strict_order: true } },
  // complete drafts: every validator-required boolean is explicit, so an unedited section is never rewritten
  baselineStrategy: { baseline_required: false },
  contextRisk: {},
  generationProfile: {
    custom_section: { n: 1 },
    hardening_options: {
      include_benign_overlap_handling: true,
      include_baseline_comparison: false,
      include_triage_evidence_fields: true,
      include_deception_confidence_logic: false,
      include_threshold_rationale_comments: true,
    },
    grounding_inputs: {
      use_behavior_object: true,
      use_dimensions: false,
      use_measurement_model: true,
      use_time_window_logic: true,
      use_baseline_strategy: true,
      use_context_risk: true,
      use_node_graph: true,
    },
  },
  downstreamHandoff: { open_in_monaco_editor: true, save_to_rule_hub: false, generate_opentide_yaml: true, append_to_workbench: false },
  isAdvopsValidated: false,
  validationSummary: {},
  updatedAt: '2026-01-01T00:00:00Z',
  nodes: [
    { id: 'f1', stepOrder: 1, nodeType: 'FEATURE', label: 'Targets', positionX: 1, positionY: 1,
      criteria: { keep: 'criteria' },
      nodeConfig: { type: 'FEATURE', feature_type: 'legacy_feature_y', output_field: 'breadth', formula: 'dcount(target)', unexposed: { a: 1 } } },
    { id: 'x1', stepOrder: 2, nodeType: 'DECISION', label: 'Decide', positionX: 1, positionY: 1,
      nodeConfig: { type: 'DECISION', downstream_recommendation: 'review_only', threshold_logic: 'breadth >= 4', note: 'keep' } },
    { id: 'e1', stepOrder: 3, nodeType: 'EVENT', label: 'Event', positionX: 1, positionY: 1, nodeConfig: {} },
  ],
  edges: [],
  validationErrors: [],
});

const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));

beforeEach(() => {
  Object.keys(mockMutations).forEach((k) => delete mockMutations[k]);
  mockRefetch.mockClear();
  mockDraft = baseDraft();
  (apolloClient.query as jest.Mock).mockReset();
  (apolloClient.query as jest.Mock).mockImplementation(async () => ({ data: { mveDraft: clone(mockDraft) } }));
  jest.spyOn(message, 'error').mockImplementation((() => undefined) as any);
  jest.spyOn(message, 'success').mockImplementation((() => undefined) as any);
  jest.spyOn(message, 'info').mockImplementation((() => undefined) as any);
});
afterEach(() => jest.restoreAllMocks());

const openTimePanel = async () => {
  await userEvent.click(screen.getByText('Time / Window Logic'));
  return screen.findByPlaceholderText('5m');
};

// ---- constraints save/reload preservation ----------------------------------------------------
describe('MVE constraints save', () => {
  test('saves only the edited field and keeps unexposed keys and untouched sections', async () => {
    render(<MveWorkbenchTab />);
    const input = await openTimePanel();
    await userEvent.clear(input);
    await userEvent.type(input, '10m');
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalledTimes(1));
    expect(mockMutations.UpdateMveDraft.mock.calls[0][0].variables).toEqual({
      draftId: 'd1',
      timeWindowLogic: { detection_window: '10m', envelope_window: '72h', sequence_gap_ms: 250, sequence_settings: { strict_order: true } },
    });
  });

  test('sections whose panels were never opened are not blanked', async () => {
    render(<MveWorkbenchTab />);
    const input = await openTimePanel();
    await userEvent.type(input, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalled());
    const vars = mockMutations.UpdateMveDraft.mock.calls[0][0].variables;
    expect(Object.keys(vars).sort()).toEqual(['draftId', 'timeWindowLogic']);
    expect(vars.generationProfile).toBeUndefined();
    expect(vars.measurementModel).toBeUndefined();
  });

  test('clearing the optional envelope removes only that key', async () => {
    render(<MveWorkbenchTab />);
    await openTimePanel();
    const env = screen.getByPlaceholderText('72h');
    await userEvent.clear(env);
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalled());
    const tw = mockMutations.UpdateMveDraft.mock.calls[0][0].variables.timeWindowLogic;
    expect('envelope_window' in tw).toBe(false);
    expect(tw.sequence_gap_ms).toBe(250);
  });

  test('no edit on a complete draft means no mutation', async () => {
    render(<MveWorkbenchTab />);
    await openTimePanel();
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(message.info).toHaveBeenCalled());
    expect(mockMutations.UpdateMveDraft).not.toHaveBeenCalled();
  });

  // Regression: drafts created before edited-fields-only saving have no explicit booleans, and
  // GENERATION_READY validation requires them. Save must persist the ones the form displays.
  describe('previously incomplete drafts', () => {
    const makeIncomplete = () => {
      const d = baseDraft();
      d.baselineStrategy = { baseline_types: ['self_baseline'] } as any;
      d.generationProfile = {
        custom_section: { n: 1 },
        hardening_options: { include_baseline_comparison: true },
        grounding_inputs: { use_dimensions: false },
      } as any;
      d.downstreamHandoff = { target_workbench_id: 'wb-9', save_to_rule_hub: false } as any;
      return d;
    };

    test('Save with no edits adds only the missing booleans and resets nothing', async () => {
      mockDraft = makeIncomplete();
      render(<MveWorkbenchTab />);
      await openTimePanel();
      await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
      await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalledTimes(1));
      const vars = mockMutations.UpdateMveDraft.mock.calls[0][0].variables;
      expect(Object.keys(vars).sort()).toEqual(['baselineStrategy', 'downstreamHandoff', 'draftId', 'generationProfile']);
      expect(vars.baselineStrategy).toEqual({ baseline_types: ['self_baseline'], baseline_required: false });
      expect(vars.generationProfile.custom_section).toEqual({ n: 1 });
      expect(vars.generationProfile.hardening_options.include_baseline_comparison).toBe(true);
      expect(vars.generationProfile.grounding_inputs.use_dimensions).toBe(false);
      expect(vars.generationProfile.grounding_inputs.use_node_graph).toBe(true);
      expect(vars.downstreamHandoff.save_to_rule_hub).toBe(false);
      expect(vars.downstreamHandoff.target_workbench_id).toBe('wb-9');
      expect(vars.downstreamHandoff.generate_opentide_yaml).toBe(true);
      expect(vars.downstreamHandoff.append_to_workbench).toBe(false);
      expect('timeWindowLogic' in vars).toBe(false);
    });

    test('Save with an edit also completes the missing booleans, keeping the edit', async () => {
      mockDraft = makeIncomplete();
      render(<MveWorkbenchTab />);
      const input = await openTimePanel();
      await userEvent.clear(input);
      await userEvent.type(input, '10m');
      await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
      await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalledTimes(1));
      const vars = mockMutations.UpdateMveDraft.mock.calls[0][0].variables;
      expect(vars.timeWindowLogic.detection_window).toBe('10m');
      expect(vars.baselineStrategy.baseline_required).toBe(false);
      expect(vars.generationProfile.hardening_options.include_baseline_comparison).toBe(true);
    });
  });

  test('newer server state is kept for unedited keys (no stale overwrite)', async () => {
    render(<MveWorkbenchTab />);
    const input = await openTimePanel();
    const newer = baseDraft();
    newer.timeWindowLogic = { ...newer.timeWindowLogic, sequence_gap_ms: 999 } as any;
    // what the server holds when the save starts; the form still shows the old load
    (apolloClient.query as jest.Mock).mockImplementation(async () => ({ data: { mveDraft: clone(newer) } }));
    await userEvent.clear(input);
    await userEvent.type(input, '10m');
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(mockMutations.UpdateMveDraft).toHaveBeenCalled());
    expect(mockMutations.UpdateMveDraft.mock.calls[0][0].variables.timeWindowLogic.sequence_gap_ms).toBe(999);
  });

  test('edit of a field changed on the server is blocked with a clear message', async () => {
    render(<MveWorkbenchTab />);
    const input = await openTimePanel();
    (apolloClient.query as jest.Mock).mockImplementation(async () => {
      const other = baseDraft();
      other.timeWindowLogic = { ...other.timeWindowLogic, detection_window: '7m' } as any;
      return { data: { mveDraft: other } };
    });
    await userEvent.clear(input);
    await userEvent.type(input, '10m');
    await userEvent.click(screen.getByRole('button', { name: 'Save Constraints' }));
    await waitFor(() => expect(message.error).toHaveBeenCalled());
    expect(String((message.error as jest.Mock).mock.calls[0][0])).toMatch(/timeDetectionWindow|changed/i);
    expect(mockMutations.UpdateMveDraft).not.toHaveBeenCalled();
  });

  test('legacy feature_set value stays visible in the picker', async () => {
    render(<MveWorkbenchTab />);
    await userEvent.click(screen.getByText('Measurement Model'));
    expect(await screen.findByText('legacy_feature_x (legacy, not in current list)')).toBeInTheDocument();
  });
});

// ---- in-place FEATURE/DECISION edit ---------------------------------------------------------
describe('MVE node edit', () => {
  const selectNode = async (id: string) => userEvent.click(await screen.findByTestId(`flow-node-${id}`));
  const editDialog = async () => ((await screen.findByText('Edit MVE Node')).closest('[role="dialog"]') as HTMLElement);
  const editButton = () => screen.getByRole('button', { name: 'Edit selected node' });

  test('edit is only available for FEATURE and DECISION nodes', async () => {
    render(<MveWorkbenchTab />);
    expect(editButton()).toBeDisabled();
    await selectNode('e1');
    expect(editButton()).toBeDisabled();
    await selectNode('f1');
    expect(editButton()).toBeEnabled();
    await selectNode('x1');
    expect(editButton()).toBeEnabled();
  });

  test('FEATURE edit shows current values and saves only formula, preserving unexposed config', async () => {
    render(<MveWorkbenchTab />);
    await selectNode('f1');
    await userEvent.click(editButton());
    const dialog = await editDialog();
    const formula = within(dialog).getByLabelText('Formula') as HTMLTextAreaElement;
    expect(formula.value).toBe('dcount(target)');
    expect((within(dialog).getByLabelText('Output Field') as HTMLInputElement).value).toBe('breadth');
    // legacy stored feature type is still shown
    expect(within(dialog).getByText('legacy_feature_y (legacy, not in current list)')).toBeInTheDocument();
    await userEvent.clear(formula);
    await userEvent.type(formula, 'dcount(target) by actor');
    await userEvent.click(within(dialog).getByRole('button', { name: /Save/ }));
    await waitFor(() => expect(mockMutations.UpdateMveNode).toHaveBeenCalledTimes(1));
    expect(mockMutations.UpdateMveNode.mock.calls[0][0].variables).toEqual({
      nodeId: 'f1',
      nodeConfig: { type: 'FEATURE', feature_type: 'legacy_feature_y', output_field: 'breadth', formula: 'dcount(target) by actor', unexposed: { a: 1 } },
    });
  });

  test('DECISION threshold edit reloads and saves exact field', async () => {
    render(<MveWorkbenchTab />);
    await selectNode('x1');
    await userEvent.click(editButton());
    const dialog = await editDialog();
    const threshold = within(dialog).getByLabelText('Threshold Logic') as HTMLTextAreaElement;
    expect(threshold.value).toBe('breadth >= 4');
    await userEvent.clear(threshold);
    await userEvent.type(threshold, 'breadth >= 5');
    await userEvent.click(within(dialog).getByRole('button', { name: /Save/ }));
    await waitFor(() => expect(mockMutations.UpdateMveNode).toHaveBeenCalled());
    expect(mockMutations.UpdateMveNode.mock.calls[0][0].variables).toEqual({
      nodeId: 'x1',
      nodeConfig: { type: 'DECISION', downstream_recommendation: 'review_only', threshold_logic: 'breadth >= 5', note: 'keep' },
    });
    expect(mockRefetch).toHaveBeenCalled();
  });

  test('required field cannot be cleared; no mutation', async () => {
    render(<MveWorkbenchTab />);
    await selectNode('f1');
    await userEvent.click(editButton());
    const dialog = await editDialog();
    await userEvent.clear(within(dialog).getByLabelText('Output Field'));
    await userEvent.click(within(dialog).getByRole('button', { name: /Save/ }));
    expect(await within(dialog).findByText(/Required for FEATURE node/)).toBeInTheDocument();
    expect(mockMutations.UpdateMveNode).not.toHaveBeenCalled();
  });

  test('exported draft blocks the edit', async () => {
    mockDraft.status = 'EXPORTED';
    render(<MveWorkbenchTab />);
    await selectNode('f1');
    await userEvent.click(editButton());
    expect(screen.queryByText('Edit MVE Node')).toBeNull();
    expect(message.info).toHaveBeenCalled();
  });

  test('stale node: field changed on server is reported, not overwritten', async () => {
    render(<MveWorkbenchTab />);
    await selectNode('x1');
    await userEvent.click(editButton());
    const dialog = await editDialog();
    (apolloClient.query as jest.Mock).mockImplementation(async () => {
      const other = baseDraft();
      (other.nodes[1].nodeConfig as any).threshold_logic = 'someone else';
      return { data: { mveDraft: other } };
    });
    const threshold = within(dialog).getByLabelText('Threshold Logic');
    await userEvent.clear(threshold);
    await userEvent.type(threshold, 'mine');
    await userEvent.click(within(dialog).getByRole('button', { name: /Save/ }));
    await waitFor(() => expect(message.error).toHaveBeenCalled());
    expect(mockMutations.UpdateMveNode).not.toHaveBeenCalled();
  });
});

// ---- truthful ADVOPS label ----------------------------------------------------------------------
describe('ADVOPS label', () => {
  test('pending state does not claim validation', () => {
    render(<MveWorkbenchTab />);
    expect(screen.queryByText('AdvOps Validated')).toBeNull();
    expect(screen.queryByText('Pending Validation')).toBeNull();
    expect(screen.getByText('No ADVOPS corpus overlap yet')).toBeInTheDocument();
  });

  test('positive state is described as corpus overlap, not validation', () => {
    mockDraft.isAdvopsValidated = true;
    render(<MveWorkbenchTab />);
    expect(screen.queryByText('AdvOps Validated')).toBeNull();
    expect(screen.getByText('ADVOPS corpus overlap found')).toBeInTheDocument();
  });
});

// ---- export: PREVIEW is non-mutating, final exports are explicit, warnings are shown ------------
describe('MVE export dialog', () => {
  const WARN = 'YAML preview (nothing saved, draft unchanged)\nWarnings:\n- time_window_logic.max_total_span_ms: legacy default of 800 ms applied';
  let clickSpy: jest.SpyInstance;
  beforeEach(() => {
    (URL as any).createObjectURL = jest.fn(() => 'blob:x');
    (URL as any).revokeObjectURL = jest.fn();
    clickSpy = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    mockMutations.ExportMveOpenTideYaml = jest.fn().mockResolvedValue({
      data: { exportMveOpenTideYaml: { success: true, message: WARN, yamlText: 'kind: VelocityDetection', generatedFileName: 'MVE-1.yaml', validationErrors: [] } },
    });
  });

  const openExport = async () => {
    render(<MveWorkbenchTab />);
    await userEvent.click(screen.getByRole('button', { name: /OpenTide/ }));
    return screen.findByText('Export MVE VelocityDetection');
  };
  const okButton = (name: RegExp) => screen.getByRole('button', { name });

  test('opens on Preview: calls PREVIEW, no download, no draft refetch, shows YAML and warnings', async () => {
    await openExport();
    await userEvent.click(okButton(/^Preview YAML$/));
    await waitFor(() => expect(mockMutations.ExportMveOpenTideYaml).toHaveBeenCalledTimes(1));
    expect(mockMutations.ExportMveOpenTideYaml.mock.calls[0][0].variables).toEqual({ draftId: 'd1', mode: 'PREVIEW' });
    expect(await screen.findByText('OpenTide VelocityDetection YAML')).toBeInTheDocument();
    expect(screen.getByDisplayValue('kind: VelocityDetection')).toBeInTheDocument();
    expect(screen.getByText(/legacy default of 800 ms applied/, { selector: 'li' })).toBeInTheDocument();
    expect(screen.getByText(/nothing saved, draft unchanged/)).toBeInTheDocument();
    expect(clickSpy).not.toHaveBeenCalled();
    expect(mockRefetch).not.toHaveBeenCalled();
  });

  test('downloading the previewed YAML is client-side only and never calls the mutation again', async () => {
    await openExport();
    await userEvent.click(okButton(/^Preview YAML$/));
    await screen.findByText('OpenTide VelocityDetection YAML');
    await userEvent.click(screen.getByRole('button', { name: /Download preview copy/ }));
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(mockMutations.ExportMveOpenTideYaml).toHaveBeenCalledTimes(1);
    expect(mockRefetch).not.toHaveBeenCalled();
  });

  test('final Save to PC is explicit: warns it marks the draft EXPORTED, then uses mode SAVE and refreshes', async () => {
    mockMutations.ExportMveOpenTideYaml.mockResolvedValue({
      data: { exportMveOpenTideYaml: { success: true, message: 'YAML generated\nWarnings:\n- a.b: w', yamlText: 'kind: X', generatedFileName: 'MVE-1.yaml', validationErrors: [] } },
    });
    await openExport();
    await userEvent.click(screen.getByText(/Save to PC/));
    expect(await screen.findByText('Save to PC is a final export')).toBeInTheDocument();
    expect(screen.getByText(/marks this draft EXPORTED \(immutable\)/)).toBeInTheDocument();
    expect(mockMutations.ExportMveOpenTideYaml).not.toHaveBeenCalled();
    await userEvent.click(okButton(/Download and mark EXPORTED/));
    await waitFor(() => expect(mockMutations.ExportMveOpenTideYaml).toHaveBeenCalledTimes(1));
    expect(mockMutations.ExportMveOpenTideYaml.mock.calls[0][0].variables.mode).toBe('SAVE');
    await waitFor(() => expect(clickSpy).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(mockRefetch).toHaveBeenCalled());
    expect(await screen.findByText(/a\.b: w/, { selector: 'li' })).toBeInTheDocument();
  });

  test('a blocked preview shows every backend error and opens no YAML', async () => {
    mockMutations.ExportMveOpenTideYaml.mockResolvedValue({
      data: { exportMveOpenTideYaml: { success: false, message: 'cannot export', yamlText: '', validationErrors: [{ message: 'FEATURE nodes are not exportable' }, { message: 'edges are not linear' }] } },
    });
    await openExport();
    await userEvent.click(okButton(/^Preview YAML$/));
    await waitFor(() => expect(message.error).toHaveBeenCalled());
    const text = String((message.error as jest.Mock).mock.calls[0][0]);
    expect(text).toMatch(/FEATURE nodes are not exportable/);
    expect(text).toMatch(/edges are not linear/);
    expect(screen.queryByText('OpenTide VelocityDetection YAML')).toBeNull();
    expect(clickSpy).not.toHaveBeenCalled();
  });

  test('the MVE rule editor opts out of the no-op commit control', async () => {
    mockEditorProps.length = 0;
    render(<MveWorkbenchTab />);
    expect(mockEditorProps.length).toBeGreaterThan(0);
    expect(mockEditorProps.every((p) => p.hideAutoCommit === true)).toBe(true);
  });
});
