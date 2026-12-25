import { createStorage } from '@sa/utils';
import type { FloatingBox } from '@/hooks/use-floating-box';
import type { ThemeSettings } from '@/theme/settings';

export type ThemeScheme = 'light' | 'dark' | 'auto';

interface LocalData {
  themeSettings: Partial<ThemeSettings>;
  siderCollapse: boolean;
  panelCollapse: boolean;
  /** 智能体聊天窗：开没开着，窗口和收起后的小助手各在哪 */
  assistantOpened: boolean;
  assistantWindow: FloatingBox;
  assistantMascot: FloatingBox;
}

export const localStg = createStorage<LocalData>('local', import.meta.env.VITE_STORAGE_PREFIX);
