import { createStorage } from '@sa/utils';
import type { FloatingBox } from '@/hooks/use-floating-box';
import type { Held } from '@/components/desktop/notices';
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
  /** 每个账号的消息看到哪了：用户编号 → 最后一条的时间 */
  assistantSeen: Record<string, string>;
  /** 按账号记录桌面提醒进度，不影响网页里是否看过消息 */
  desktopNotices: Record<string, Held>;
  /** 每个账号哪天说过“有几件事等着办”：用户编号 → 日期 */
  assistantGreeted: Record<string, string>;
  /** 停在某一页时搭过的话：今天说过的、以后不再说的 */
  assistantHints: { day: string; said: string[]; off: string[] };
}

export const localStg = createStorage<LocalData>('local', import.meta.env.VITE_STORAGE_PREFIX);
