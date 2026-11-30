import { useEffect, useState } from 'react';
import { apiAuthService } from '@/services/api/auth';

export function usePermission(code: string) {
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    let active = true;
    void apiAuthService
      .getPermissions()
      .then((values) => {
        if (active) setAllowed(values.includes(code));
      })
      .catch(() => active && setAllowed(false));
    return () => {
      active = false;
    };
  }, [code]);
  return allowed;
}
