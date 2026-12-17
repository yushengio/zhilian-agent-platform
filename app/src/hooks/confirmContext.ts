import { createContext } from 'react';
export const confirmContext = createContext<{
  confirm: (message: string) => Promise<boolean>;
  ask: (message: string, value?: string) => Promise<string | null>;
}>({
  confirm: async () => {
    throw new Error('缺少确认弹窗容器');
  },
  ask: async () => {
    throw new Error('缺少确认弹窗容器');
  },
});
