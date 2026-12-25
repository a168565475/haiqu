import type { Component } from 'vue';
import {
  Bell,
  Brush,
  ChatDotRound,
  Coin,
  Files,
  Key,
  Operation,
  Postcard,
  Promotion,
  Timer
} from '@element-plus/icons-vue';
import type { SystemSettingsKey } from '@/config/systemSettings';

/** 10 个入口按用途分成三组，方便第一次用的人找 */
export const settingGroups: Array<{ label: string; keys: SystemSettingsKey[] }> = [
  { label: '业务资料与规则', keys: ['masterData', 'dictionary', 'parameters', 'numberRules', 'inquiry'] },
  { label: '消息通知', keys: ['notifications', 'sendRecords', 'wecom'] },
  { label: '权限与系统', keys: ['access', 'theme'] }
];

export const settingIcons: Record<SystemSettingsKey, Component> = {
  masterData: Coin,
  dictionary: Files,
  parameters: Operation,
  numberRules: Postcard,
  inquiry: Timer,
  notifications: Bell,
  sendRecords: Promotion,
  wecom: ChatDotRound,
  access: Key,
  theme: Brush
};
