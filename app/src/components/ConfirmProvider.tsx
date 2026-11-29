import { useEffect, useCallback, useRef, useState, type ReactNode } from 'react';
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogAction,
  AlertDialogCancel,
} from './ui/alert-dialog';
import { Input } from './ui/input';
import { confirmContext } from '@/hooks/confirmContext';

type Pending = { message: string; value?: string; input: boolean };
export default function ConfirmProvider({ children }: { children: ReactNode }) {
  const [pending, setPending] = useState<Pending | null>(null);
  const resolver = useRef<((value: string | boolean | null) => void) | null>(null);
  useEffect(
    () => () => {
      resolver.current?.(null);
      resolver.current = null;
    },
    [],
  );
  const open = useCallback(
    (message: string, input: boolean, value = '') =>
      new Promise<string | boolean | null>((resolve) => {
        resolver.current?.(null);
        resolver.current = resolve;
        setPending({ message, input, value });
      }),
    [],
  );
  const finish = (accepted: boolean) => {
    resolver.current?.(accepted ? (pending?.input ? (pending.value ?? '') : true) : null);
    resolver.current = null;
    setPending(null);
  };
  const confirm = useCallback(
    async (message: string) => (await open(message, false)) === true,
    [open],
  );
  const ask = useCallback(
    async (message: string, value = '') => {
      const result = await open(message, true, value);
      return typeof result === 'string' ? result : null;
    },
    [open],
  );
  return (
    <confirmContext.Provider value={{ confirm, ask }}>
      {children}
      <AlertDialog
        open={pending !== null}
        onOpenChange={(value) => {
          if (!value) finish(false);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>请确认</AlertDialogTitle>
            <AlertDialogDescription className="whitespace-pre-wrap">
              {pending?.message}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {pending?.input && (
            <Input
              aria-label="输入内容"
              value={pending.value}
              onChange={(e) => setPending({ ...pending, value: e.target.value })}
            />
          )}
          <AlertDialogFooter>
            <AlertDialogCancel onClick={() => finish(false)}>取消</AlertDialogCancel>
            <AlertDialogAction onClick={() => finish(true)}>确认</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </confirmContext.Provider>
  );
}
