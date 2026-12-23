import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { App } from 'antd';

jest.mock('../utils/authSession', () => ({
  getStoredAccessToken: () => 'fake-token',
}));

jest.mock('../config/env', () => ({
  getApiBaseUrl: () => 'http://localhost:8000',
}));

const mockUseQuery = jest.fn();
const mockUseMutation = jest.fn();

jest.mock('@apollo/client', () => ({
  gql: (literals: TemplateStringsArray, ...placeholders: string[]) =>
    literals.reduce((acc, lit, i) => acc + lit + (placeholders[i] ?? ''), ''),
}));

jest.mock('@apollo/client/react', () => ({
  useQuery: (...args: unknown[]) => mockUseQuery(...args),
  useMutation: (...args: unknown[]) => mockUseMutation(...args),
}));

jest.mock('./settings/PlatformCredentials', () => () => <div data-testid="platform-credentials" />);
jest.mock('./settings/HefPublishTargets', () => () => <div data-testid="hef-publish-targets" />);
jest.mock('./settings/AITasks', () => () => <div data-testid="ai-tasks-tab" />);
jest.mock('./settings/InstanceSharing', () => () => <div data-testid="instance-sharing" />);

import { SystemUpdateTab } from './ConfigurationPage';

describe('SystemUpdateTab', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseQuery.mockReturnValue({ data: {}, loading: false, error: null, refetch: jest.fn() });
    mockUseMutation.mockReturnValue([jest.fn(), { loading: false }]);
  });

  test('shows superuser-only warning when viewer is not superuser', () => {
    render(
      <App>
        <SystemUpdateTab isSuperuser={false} />
      </App>
    );

    expect(screen.getByText(/restricted to superuser accounts/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /update now/i })).not.toBeInTheDocument();
  });

  test('offers host-only upgrade instructions, never an in-container update button', async () => {
    const fetchMock = jest.spyOn(global, 'fetch').mockResolvedValue({
      ok: true,
      json: async () => ({
        current_version: '1.0.0', local_version: '1.0.0',
        repository: { version: '1.0.1' }, update_available: true,
        update_capability: { can_update: false, reason: 'Update from Docker host' },
      }),
    } as Response);
    render(<App><SystemUpdateTab isSuperuser={true} /></App>);
    await waitFor(() => expect(screen.getByText('1.0.1')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /update now/i })).toBeNull();
    expect(screen.getByText('git pull --ff-only')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /check versions/i }));
    expect(fetchMock.mock.calls.every(([url]) => String(url).endsWith('/update/check'))).toBe(true);
    fetchMock.mockRestore();
  });

  test('hides update warning when local and repository versions match', async () => {
    const fetchMock = jest.spyOn(global, 'fetch').mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith('/api/system/config/update/check')) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            current_version: '1.0.1',
            local_version: '1.0.1',
            repository: {
              version: '1.0.1',
              source: 'git origin/main:VERSION',
              checked_at: '2026-01-01T00:00:00Z',
              error: null,
            },
            update_available: false,
            build: { commit: 'abc123' },
            update_capability: { can_update: true, reason: 'ok' },
            running_job_id: null,
          }),
        } as Response);
      }
      return Promise.reject(new Error(`Unexpected fetch URL: ${url}`));
    });

    render(
      <App>
        <SystemUpdateTab isSuperuser={true} />
      </App>
    );

    await waitFor(() => {
      expect(screen.getByText(/Version Status:/i)).toBeInTheDocument();
    });

    expect(screen.queryByText(/You should update your copy of HEFAISTOS\./i)).not.toBeInTheDocument();
    fetchMock.mockRestore();
  });
});
