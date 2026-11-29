import type { ReactNode } from 'react';
import { usePermission } from '@/hooks/usePermission';

export default function RequirePermission({
  code,
  children,
}: {
  code: string;
  children: ReactNode;
}) {
  const allowed = usePermission(code);
  return allowed ? (
    <>{children}</>
  ) : (
    <main className="p-6">
      <h1>无权限访问</h1>
      <p>当前账号没有此页面的访问权限。</p>
    </main>
  );
}
