import type { ThemeScheme } from '@/utils/storage';

export type LayoutMode = 'vertical' | 'vertical-mix' | 'horizontal' | 'horizontal-mix';
export type TabMode = 'chrome' | 'button';

/** 「主题配置」里可以调的项目；每台电脑的浏览器各存一份 */
export interface ThemeSettings {
  themeScheme: ThemeScheme;
  /** 左侧菜单的底色；空表示跟页面一样 */
  siderColor: string;
  grayscale: boolean;
  colourWeakness: boolean;
  layoutMode: LayoutMode;
  themeColor: string;
  headerHeight: number;
  breadcrumbVisible: boolean;
  breadcrumbIcon: boolean;
  tabVisible: boolean;
  tabHeight: number;
  tabMode: TabMode;
  siderWidth: number;
  /** 鼠标移到卡片和左侧菜单上时，边缘跟着发亮 */
  edgeGlow: boolean;
}

export const defaultThemeSettings: Readonly<ThemeSettings> = {
  themeScheme: 'light',
  siderColor: '#16263a',
  grayscale: false,
  colourWeakness: false,
  layoutMode: 'vertical',
  themeColor: '#3975ab',
  headerHeight: 56,
  breadcrumbVisible: true,
  breadcrumbIcon: true,
  tabVisible: true,
  tabHeight: 44,
  tabMode: 'chrome',
  siderWidth: 210,
  edgeGlow: true
};

/** ERP 配色的标识比主色更亮，取自旧 ERP；与 tokens.css 的 --erp-logo-color 一致 */
export const erpLogoColor = '#207cda';

export const themeSwatches = [
  '#3975ab',
  '#5b63f2',
  '#3b82f6',
  '#0ea5e9',
  '#06b6d4',
  '#10b981',
  '#22c55e',
  '#84cc16',
  '#f59e0b',
  '#f97316',
  '#ef4444',
  '#ec4899',
  '#8b5cf6'
];

export const siderSwatches = ['#001428', '#16263a', '#1f2937', '#134e4a', '#3b2f63', '#eef2f7'];
/** 「深色侧边栏」开关打开时用的底色 */
export const [darkSiderColor] = siderSwatches as [string, ...string[]];

/** 一键切换的整套配色；选完还能单独改其中一项 */
export const colorPresets: Array<{ label: string } & Pick<ThemeSettings, 'themeColor' | 'siderColor'>> = [
  {
    label: 'ERP 配色（默认）',
    themeColor: defaultThemeSettings.themeColor,
    siderColor: defaultThemeSettings.siderColor
  },
  { label: '紫蓝', themeColor: '#5b63f2', siderColor: '' }
];
