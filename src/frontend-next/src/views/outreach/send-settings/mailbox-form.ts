import type { MailSecurity, SendChannel, SendingMailbox, SendingMailboxCreate } from '@/types/outreach';

export const SECURITIES: Array<{ value: MailSecurity; label: string }> = [
  { value: 'SSL', label: 'SSL' },
  { value: 'STARTTLS', label: 'STARTTLS' },
  { value: 'NONE', label: '不加密（仅开发）' }
];

export const CHANNELS: Array<{ value: SendChannel; label: string }> = [
  { value: 'SMTP', label: '邮箱直发' },
  { value: 'CHANGYOU', label: '畅邮云投' }
];

export const channelLabel = (value: SendChannel) => CHANNELS.find(item => item.value === value)?.label || value;

export const emptyMailboxForm = () => ({
  display_name: '',
  username: '',
  smtp_host: '',
  smtp_port: 465,
  smtp_security: 'SSL' as MailSecurity,
  imap_enabled: false,
  imap_host: '',
  imap_port: 993,
  imap_security: 'SSL' as MailSecurity,
  use_for_sending: true,
  signature: ''
});

/** 编辑窗口的内容；没设过服务器的邮箱带出常用端口和加密方式 */
export function mailboxForm(mailbox: SendingMailbox): ReturnType<typeof emptyMailboxForm> {
  return {
    display_name: mailbox.display_name,
    username: mailbox.username,
    smtp_host: mailbox.smtp_host,
    smtp_port: mailbox.smtp_port || 465,
    smtp_security: mailbox.smtp_security || 'SSL',
    imap_enabled: mailbox.imap_enabled,
    imap_host: mailbox.imap_host,
    imap_port: mailbox.imap_port || 993,
    imap_security: mailbox.imap_security || 'SSL',
    use_for_sending: mailbox.use_for_sending,
    signature: mailbox.signature || ''
  };
}

export const newMailbox = (): SendingMailboxCreate => ({
  email_address: '',
  display_name: '',
  username: '',
  password: '',
  smtp_host: '',
  smtp_port: 465,
  smtp_security: 'SSL',
  imap_host: '',
  imap_port: 993,
  imap_security: 'SSL'
});

const presets: Record<string, [smtp: string, imap: string]> = {
  '163.com': ['smtp.163.com', 'imap.163.com'],
  '126.com': ['smtp.126.com', 'imap.126.com'],
  'qq.com': ['smtp.qq.com', 'imap.qq.com']
};

/** 常见邮箱自动带出服务器；已经填过的不改 */
export function presetServers(form: SendingMailboxCreate): Partial<SendingMailboxCreate> {
  const preset = presets[form.email_address.trim().toLowerCase().split('@')[1] || ''];
  if (!preset) return {};
  return {
    ...(form.smtp_host ? {} : { smtp_host: preset[0], smtp_port: 465, smtp_security: 'SSL' as const }),
    ...(form.imap_host ? {} : { imap_host: preset[1], imap_port: 993, imap_security: 'SSL' as const })
  };
}

/** 换加密方式时把收信端口换成对应的常用端口；填过特殊端口的不动 */
export function imapPortFor(security: MailSecurity, current: number) {
  const ports: Partial<Record<MailSecurity, number>> = { SSL: 993, STARTTLS: 143 };
  return [993, 143].includes(current) ? (ports[security] ?? current) : current;
}
