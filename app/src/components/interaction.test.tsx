import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { it, expect, vi } from 'vitest';
import ConfirmProvider from './ConfirmProvider';
import { useConfirm } from '@/hooks/useConfirm';
import LoadErrorBoundary from './LoadErrorBoundary';
import { reportLoadError } from '@/hooks/loadError';
it('confirmation waits for explicit dialog action', async () => {
  const action = vi.fn();
  function Page() {
    const { confirm } = useConfirm();
    return (
      <button
        onClick={async () => {
          if (await confirm('确认删除？')) action();
        }}
      >
        删除
      </button>
    );
  }
  render(
    <ConfirmProvider>
      <Page />
    </ConfirmProvider>,
  );
  fireEvent.click(screen.getByText('删除'));
  expect(action).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByText('确认'));
  await waitFor(() => expect(action).toHaveBeenCalledOnce());
});
it('loading failure shows retry instead of endless loading', () => {
  render(
    <LoadErrorBoundary>
      <button onClick={() => reportLoadError()}>加载页面</button>
    </LoadErrorBoundary>,
  );
  fireEvent.click(screen.getByText('加载页面'));
  expect(screen.getByText('加载失败，请检查网络连接和后端服务。')).toBeInTheDocument();
  fireEvent.click(screen.getByText('重试'));
  expect(screen.getByText('加载页面')).toBeInTheDocument();
});

it('ignores load failures from a previous route', () => {
  window.history.replaceState({}, '', '/current');
  render(
    <LoadErrorBoundary>
      <span>当前页面</span>
    </LoadErrorBoundary>,
  );
  act(() =>
    window.dispatchEvent(new CustomEvent('page-load-error', { detail: { pathname: '/previous' } })),
  );
  expect(screen.getByText('当前页面')).toBeInTheDocument();
});
