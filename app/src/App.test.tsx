import { render, screen } from '@testing-library/react';
import { it, expect, vi } from 'vitest';
vi.mock('@/components/AuthGuard', () => ({
  default: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock('@/layouts/DashboardLayout', async () => {
  const { Outlet } = await import('react-router-dom');
  return { default: () => <Outlet /> };
});
import App from './App';
it('removed personal settings URL renders404', async () => {
  window.history.replaceState({}, '', '/settings');
  render(<App />);
  expect(await screen.findByText('404')).toBeInTheDocument();
});
