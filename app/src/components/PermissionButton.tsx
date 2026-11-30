import type { ComponentProps } from 'react';
import { usePermission } from '@/hooks/usePermission';
import { Button } from '@/components/ui/button';

export default function PermissionButton({
  code,
  ...props
}: ComponentProps<typeof Button> & { code: string }) {
  const allowed = usePermission(code);
  return allowed ? <Button {...props} /> : null;
}
