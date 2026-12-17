import { Fragment, useEffect, useState, type ReactNode } from 'react';
import ListState from './ListState';

export default function LoadErrorBoundary({ children }: { children: ReactNode }) {
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const pathname = window.location.pathname;
    const onError = (event: Event) => {
      if ((event as CustomEvent<{ pathname: string }>).detail?.pathname === pathname)
        setFailed(true);
    };
    window.addEventListener('page-load-error', onError);
    return () => window.removeEventListener('page-load-error', onError);
  }, []);
  return failed ? (
    <ListState
      state="error"
      onRetry={() => {
        setFailed(false);
        setAttempt((value) => value + 1);
      }}
    />
  ) : (
    <Fragment key={attempt}>{children}</Fragment>
  );
}
