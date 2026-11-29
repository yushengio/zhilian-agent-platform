import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getPermissions } = vi.hoisted(() => ({ getPermissions: vi.fn<() => Promise<string[]>>() }));
vi.mock('@/services/api/auth', () => ({ apiAuthService: { getPermissions } }));

import { usePermission } from './usePermission';

function PermissionButton() {
  const allowed = usePermission('agent:create');
  return allowed ? <button>新建 Agent</button> : null;
}

describe('usePermission', () => {
  beforeEach(() => getPermissions.mockReset());

  it('hides an action when the permission is absent', async () => {
    getPermissions.mockResolvedValue(['agent:read']);
    render(<PermissionButton />);
    await waitFor(() => expect(getPermissions).toHaveBeenCalledOnce());
    expect(screen.queryByRole('button', { name: '新建 Agent' })).not.toBeInTheDocument();
  });
});
