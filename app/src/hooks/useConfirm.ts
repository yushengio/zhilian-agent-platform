import { useContext } from 'react';
import { confirmContext } from './confirmContext';

export function useConfirm() {
  return useContext(confirmContext);
}
