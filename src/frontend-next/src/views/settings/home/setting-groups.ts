import type { Component } from 'vue';
import {
  Bell,
  Brush,
  ChatDotRound,
  ChatLineRound,
  Coin,
  Connection,
  Cpu,
  Files,
  Key,
  Message,
  Operation,
  Postcard,
  Promotion,
  Setting,
  Timer
} from '@element-plus/icons-vue';
import type { SystemSettingsKey } from '@/config/systemSettings';

/** 入口按用途分成几组，方便第一次用的人找 */
export const settingGroups: Array<{ label: string; keys: SystemSettingsKey[] }> = [
  { label: '业务资料与规则', keys: ['production', 'masterData', 'dictionary', 'parameters', 'numberRules', 'inquiry'] },
  { label: '消息与邮件', keys: ['notifications', 'sendRecords', 'wecom', 'email'] },
  { label: '人工智能', keys: ['aiModels', 'assistant'] },
  { label: '权限与系统', keys: ['access', 'codex', 'theme'] }
];

export const settingIcons: Record<SystemSettingsKey, Component> = {
  production: Setting,
  masterData: Coin,
  dictionary: Files,
  parameters: Operation,
  numberRules: Postcard,
  inquiry: Timer,
  notifications: Bell,
  sendRecords: Promotion,
  wecom: ChatDotRound,
  email: Message,
  access: Key,
  codex: Connection,
  theme: Brush,
  aiModels: Cpu,
  assistant: ChatLineRound
};
