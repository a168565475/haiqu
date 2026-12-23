import { createStorage } from '@sa/utils';
import type { ThemeSettings } from '@/theme/settings';

export type ThemeScheme = 'light' | 'dark' | 'auto';

interface LocalData {
  themeSettings: Partial<ThemeSettings>;
  siderCollapse: boolean;
  panelCollapse: boolean;
}

export const localStg = createStorage<LocalData>('local', import.meta.env.VITE_STORAGE_PREFIX);
