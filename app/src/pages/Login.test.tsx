import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { getCaptcha, login, isLoggedIn, getPublicSettings } = vi.hoisted(() => ({
  getCaptcha: vi.fn(),
  login: vi.fn(),
  isLoggedIn: vi.fn(),
  getPublicSettings: vi.fn(),
}));

vi.mock('@/services/api/auth', () => ({ apiAuthService: { getCaptcha, login, isLoggedIn } }));
vi.mock('@/services/api/system', () => ({ apiSystemService: { getPublicSettings } }));

import Login from './Login';

function renderLogin() {
  return render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<p>HOME_ROUTE</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('Login page', () => {
  beforeEach(() => {
    getCaptcha
      .mockReset()
      .mockResolvedValue({ key: 'captcha-key', image: 'data:image/png;base64,AA==' });
    login.mockReset().mockResolvedValue({ access_token: 'test-token', token_type: 'bearer' });
    isLoggedIn.mockReset().mockReturnValue(false);
    getPublicSettings.mockReset().mockResolvedValue({ site_name: 'Test Site' });
  });

  it('blocks submission when the required fields are invalid', async () => {
    renderLogin();
    await screen.findByText('Test Site');
    fireEvent.click(screen.getByRole('button', { name: '登录' }));
    expect(login).not.toHaveBeenCalled();
    expect(await screen.findByText('请输入用户名')).toBeInTheDocument();
  });

  it('validates and submits credentials, then navigates home', async () => {
    renderLogin();
    fireEvent.change(await screen.findByLabelText('用户名'), { target: { value: 'admin' } });
    fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'secure-pass' } });
    fireEvent.change(screen.getByLabelText('验证码'), { target: { value: 'E2E7' } });
    fireEvent.click(screen.getByRole('button', { name: '登录' }));
    await waitFor(() =>
      expect(login).toHaveBeenCalledWith({
        username: 'admin',
        password: 'secure-pass',
        captcha_key: 'captcha-key',
        captcha_code: 'E2E7',
      }),
    );
    expect(await screen.findByText('HOME_ROUTE')).toBeInTheDocument();
  });
});
