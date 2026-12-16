import React from 'react';
import { render, screen } from '@testing-library/react';
import DetectionRuleEditorModal from './DetectionRuleEditorModal';
import { useLazyQuery, useMutation, useQuery } from '@apollo/client/react';

jest.mock('./DataSourcePicker', () => () => <div />);
jest.mock('./RulePicker', () => () => <div />);
jest.mock('./DetectionRuleEditor', () => ({ value }: { value: string }) => <textarea aria-label="Rule content" value={value} readOnly />);
jest.mock('./OpenTideMetadataPreview', () => () => <div />);
jest.mock('./MarkdownRenderer', () => ({ MarkdownRenderer: () => <div /> }));
jest.mock('./ui/PixelIcon', () => ({ PixelIcon: () => <span /> }));
jest.mock('react-syntax-highlighter', () => ({ Prism: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
jest.mock('react-syntax-highlighter/dist/esm/styles/prism', () => ({ vscDarkPlus: {} }));
jest.mock('@apollo/client/react', () => ({ useMutation: jest.fn(), useQuery: jest.fn(), useLazyQuery: jest.fn() }));

// The backend SaveDetectionRule/SaveAllDetectionRules mutations accept autoCommit but never act on
// it (commitSha is always null), so the shared "Commit to Repository" checkbox is a no-op.
// Only the MVE caller opts out; every other caller keeps the control unchanged.
const props = {
  visible: true,
  onClose: jest.fn(),
  onSave: jest.fn(),
  playbookId: '11111111-1111-1111-1111-111111111111',
  initialRule: 'index=main',
  initialFormat: 'SPL' as const,
  initialMode: 'manual' as const,
};

describe('DetectionRuleEditorModal commit control', () => {
  let saveMutation: jest.Mock;
  beforeEach(() => {
    saveMutation = jest.fn().mockResolvedValue({ data: {} });
    (useMutation as jest.Mock).mockImplementation(() => [saveMutation, { loading: false }]);
    (useQuery as jest.Mock).mockReturnValue({ refetch: jest.fn().mockResolvedValue({}), data: { me: { id: '1', username: 't', role: 'ADMIN' } } });
    (useLazyQuery as jest.Mock).mockReturnValue([jest.fn()]);
  });

  test('default: the existing control is still shown', () => {
    render(<DetectionRuleEditorModal {...props} />);
    expect(screen.getByRole('checkbox', { name: /commit to repository/i })).toBeInTheDocument();
  });

  test('hideAutoCommit removes the control and its message input', () => {
    render(<DetectionRuleEditorModal {...props} hideAutoCommit />);
    expect(screen.queryByRole('checkbox', { name: /commit to repository/i })).toBeNull();
    expect(screen.queryByPlaceholderText(/commit message/i)).toBeNull();
  });
});
