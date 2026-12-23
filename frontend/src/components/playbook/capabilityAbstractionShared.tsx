import React, { useEffect } from 'react';
import { gql } from '@apollo/client';
import { Form, Input, Modal, Select, Switch } from 'antd';

import { TlpSelect } from '../ui/TlpSelect';

const { TextArea } = Input;

export const CAPABILITY_ABSTRACTIONS_QUERY = gql`
  query CapabilityAbstractions($techniqueId: String, $includeBaseline: Boolean) {
    capabilityAbstractions(techniqueId: $techniqueId, includeBaseline: $includeBaseline) {
      id
      abstractionLayer
      componentArtifact
      adversaryPurpose
      commonEvasions
      expectedObservables
      applicableTelemetry
      detectionValue
      robustnessLevel
      tlpClassification
      column
      sourceKind
      reviewStatus
      allowRemotePull
      version
      organizationName
      isEditable
      isSharedBaseline
      createdAt
      updatedAt
      technique {
        techniqueId
        name
      }
    }
  }
`;

export const ALL_ATTACK_TECHNIQUES_QUERY = gql`
  query AllAttackTechniquesForCAL($search: String, $limit: Int) {
    allAttackTechniques(search: $search, limit: $limit) {
      id
      techniqueId
      name
    }
  }
`;

export const CREATE_CAPABILITY_ABSTRACTION_MUTATION = gql`
  mutation CreateCapabilityAbstraction(
    $techniqueId: String!
    $abstractionLayer: String!
    $componentArtifact: String!
    $adversaryPurpose: String
    $commonEvasions: String
    $expectedObservables: String
    $applicableTelemetry: String
    $detectionValue: String
    $robustnessLevel: Int
    $tlpClassification: String
    $column: String
    $reviewStatus: String
    $allowRemotePull: Boolean
  ) {
    createCapabilityAbstraction(
      techniqueId: $techniqueId
      abstractionLayer: $abstractionLayer
      componentArtifact: $componentArtifact
      adversaryPurpose: $adversaryPurpose
      commonEvasions: $commonEvasions
      expectedObservables: $expectedObservables
      applicableTelemetry: $applicableTelemetry
      detectionValue: $detectionValue
      robustnessLevel: $robustnessLevel
      tlpClassification: $tlpClassification
      column: $column
      reviewStatus: $reviewStatus
      allowRemotePull: $allowRemotePull
    ) {
      capabilityAbstraction {
        id
        abstractionLayer
      }
    }
  }
`;

export const UPDATE_CAPABILITY_ABSTRACTION_MUTATION = gql`
  mutation UpdateCapabilityAbstraction(
    $capabilityAbstractionId: UUID!
    $abstractionLayer: String
    $componentArtifact: String
    $adversaryPurpose: String
    $commonEvasions: String
    $expectedObservables: String
    $applicableTelemetry: String
    $detectionValue: String
    $robustnessLevel: Int
    $tlpClassification: String
    $column: String
    $reviewStatus: String
    $allowRemotePull: Boolean
  ) {
    updateCapabilityAbstraction(
      capabilityAbstractionId: $capabilityAbstractionId
      abstractionLayer: $abstractionLayer
      componentArtifact: $componentArtifact
      adversaryPurpose: $adversaryPurpose
      commonEvasions: $commonEvasions
      expectedObservables: $expectedObservables
      applicableTelemetry: $applicableTelemetry
      detectionValue: $detectionValue
      robustnessLevel: $robustnessLevel
      tlpClassification: $tlpClassification
      column: $column
      reviewStatus: $reviewStatus
      allowRemotePull: $allowRemotePull
    ) {
      capabilityAbstraction {
        id
      }
    }
  }
`;

export const DELETE_CAPABILITY_ABSTRACTION_MUTATION = gql`
  mutation DeleteCapabilityAbstraction($capabilityAbstractionId: UUID!) {
    deleteCapabilityAbstraction(capabilityAbstractionId: $capabilityAbstractionId) {
      ok
    }
  }
`;

export const LAYER_OPTIONS = [
  { value: 'TOOL', label: 'Tool / Binary' },
  { value: 'API_EXPORT', label: 'API / Export' },
  { value: 'COM_IPC', label: 'COM / IPC' },
  { value: 'REGISTRY_OBJECT', label: 'Registry Object' },
  { value: 'PROTOCOL', label: 'Protocol' },
  { value: 'PROCESS_BEHAVIOR', label: 'Process Behavior' },
  { value: 'NETWORK_BEHAVIOR', label: 'Network Behavior' },
];

export const REVIEW_STATUS_OPTIONS = [
  { value: 'DRAFT', label: 'Draft' },
  { value: 'REVIEWED', label: 'Reviewed' },
  { value: 'APPROVED', label: 'Approved' },
];

export const ROBUSTNESS_LEVEL_OPTIONS = [
  { value: 1, label: '1 - Ephemeral' },
  { value: 2, label: '2 - Implementation / attacker-controlled' },
  { value: 3, label: '3 - System-constrained interaction' },
  { value: 4, label: '4 - Low-variance behavior' },
  { value: 5, label: '5 - Invariant / core to technique' },
];

export const COLUMN_OPTIONS = [
  { value: 'A', label: 'Column A: Application' },
  { value: 'U', label: 'Column U: User-Mode' },
  { value: 'K', label: 'Column K: Kernel-Mode' },
  { value: 'P', label: 'Column P: Payload Visibility' },
  { value: 'H', label: 'Column H: Header Visibility' },
];

export type CapabilityAbstractionEntry = {
  id: string;
  abstractionLayer: string;
  componentArtifact: string;
  adversaryPurpose?: string;
  commonEvasions?: string;
  expectedObservables?: string;
  applicableTelemetry?: string;
  detectionValue?: string;
  robustnessLevel?: number;
  tlpClassification?: string;
  column?: string;
  sourceKind?: string;
  reviewStatus?: string;
  allowRemotePull?: boolean;
  version?: number;
  organizationName?: string;
  isEditable?: boolean;
  isSharedBaseline?: boolean;
  createdAt?: string;
  updatedAt?: string;
  technique?: {
    techniqueId: string;
    name: string;
  };
};

export type AttackTechniqueOption = {
  id: string;
  techniqueId: string;
  name: string;
};

export type CapabilityAbstractionFormValues = {
  techniqueId?: string;
  abstractionLayer: string;
  componentArtifact: string;
  adversaryPurpose?: string;
  commonEvasions?: string;
  expectedObservables?: string;
  applicableTelemetry?: string;
  detectionValue?: string;
  robustnessLevel?: number;
  tlpClassification?: string;
  column?: string;
  reviewStatus?: string;
  allowRemotePull?: boolean;
};

export function getLayerLabel(layer: string): string {
  return LAYER_OPTIONS.find((option) => option.value === layer)?.label || layer;
}

export function getColumnLabel(column?: string): string {
  return COLUMN_OPTIONS.find((option) => option.value === column)?.label || column || 'Not specified';
}

interface CapabilityAbstractionFormModalProps {
  canReview?: boolean;
  open: boolean;
  editingEntry: CapabilityAbstractionEntry | null;
  defaultTechniqueId?: string;
  techniqueOptions: Array<{ value: string; label: string }>;
  attackTechniquesLoading?: boolean;
  saving?: boolean;
  onTechniqueSearch: (search: string) => void;
  onTechniqueFocus: () => void;
  onCancel: () => void;
  onSave: (values: CapabilityAbstractionFormValues) => Promise<void> | void;
}

export const CapabilityAbstractionFormModal: React.FC<CapabilityAbstractionFormModalProps> = ({
  open,
  canReview = false,
  editingEntry,
  defaultTechniqueId,
  techniqueOptions,
  attackTechniquesLoading = false,
  saving = false,
  onTechniqueSearch,
  onTechniqueFocus,
  onCancel,
  onSave,
}) => {
  const [form] = Form.useForm<CapabilityAbstractionFormValues>();

  useEffect(() => {
    if (!open) {
      return;
    }

    if (editingEntry) {
      form.setFieldsValue({
        abstractionLayer: editingEntry.abstractionLayer,
        componentArtifact: editingEntry.componentArtifact,
        adversaryPurpose: editingEntry.adversaryPurpose,
        commonEvasions: editingEntry.commonEvasions,
        expectedObservables: editingEntry.expectedObservables,
        applicableTelemetry: editingEntry.applicableTelemetry,
        detectionValue: editingEntry.detectionValue,
        robustnessLevel: editingEntry.robustnessLevel,
        tlpClassification: editingEntry.tlpClassification || 'AMBER+STRICT',
        column: editingEntry.column,
        reviewStatus: editingEntry.reviewStatus,
        allowRemotePull: Boolean(editingEntry.allowRemotePull),
      });
      return;
    }

    form.resetFields();
    form.setFieldsValue({
      reviewStatus: 'DRAFT',
      tlpClassification: 'AMBER+STRICT',
      allowRemotePull: false,
      techniqueId: defaultTechniqueId,
    });
  }, [defaultTechniqueId, editingEntry, form, open]);

  return (
    <Modal
      title={editingEntry ? 'Edit Capability Abstraction' : 'Add Capability Abstraction'}
      open={open}
      onCancel={onCancel}
      onOk={async () => {
        const values = await form.validateFields();
        if (!canReview) delete values.reviewStatus;
        await onSave(values);
      }}
      okButtonProps={{ loading: saving }}
      destroyOnClose
      className="capability-library-modal"
    >
      <Form<CapabilityAbstractionFormValues> form={form} layout="vertical">
        {!editingEntry && (
          <Form.Item
            name="techniqueId"
            label="ATT&CK technique"
            rules={[{ required: true, message: 'Please select an ATT&CK technique.' }]}
          >
            <Select
              showSearch
              allowClear
              filterOption={(input, option) =>
                String(option?.label || '').toLowerCase().includes(input.toLowerCase())
              }
              placeholder="Select ATT&CK technique"
              options={techniqueOptions}
              loading={attackTechniquesLoading}
              onSearch={onTechniqueSearch}
              onFocus={onTechniqueFocus}
            />
          </Form.Item>
        )}
        <Form.Item name="abstractionLayer" label="Abstraction layer" rules={[{ required: true }]}>
          <Select options={LAYER_OPTIONS} />
        </Form.Item>
        <Form.Item name="componentArtifact" label="Component / artifact" rules={[{ required: true }]}>
          <Input />
        </Form.Item>
        <Form.Item name="adversaryPurpose" label="Adversary purpose">
          <TextArea rows={2} />
        </Form.Item>
        <Form.Item name="commonEvasions" label="Common evasions / variations">
          <TextArea rows={2} />
        </Form.Item>
        <Form.Item name="expectedObservables" label="Expected observables">
          <TextArea rows={2} />
        </Form.Item>
        <Form.Item name="applicableTelemetry" label="Applicable telemetry">
          <TextArea rows={2} />
        </Form.Item>
        <Form.Item name="detectionValue" label="Detection value">
          <TextArea rows={2} />
        </Form.Item>
        <Form.Item name="tlpClassification" label="TLP Classification" rules={[{ required: true }]}><TlpSelect /></Form.Item>
        <Form.Item name="robustnessLevel" label="Robustness level">
          <Select options={ROBUSTNESS_LEVEL_OPTIONS} />
        </Form.Item>
        <Form.Item name="column" label="Column">
          <Select allowClear options={COLUMN_OPTIONS} />
        </Form.Item>
        <Form.Item
          name="allowRemotePull"
          label="Allow remote pull"
          valuePropName="checked"
          extra="Only approved entries with this setting enabled can be shared with remote HEFAISTOS instances."
        >
          <Switch />
        </Form.Item>
        <Form.Item name="reviewStatus" label="Review status">
          <Select disabled={!canReview} options={REVIEW_STATUS_OPTIONS} />
        </Form.Item>
      </Form>
    </Modal>
  );
};
