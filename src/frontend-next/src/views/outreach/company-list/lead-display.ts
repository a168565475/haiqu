import type { StatusTone } from '@/components/list/status-tone';
import type { LeadCompanyDetail, OutreachContact } from '@/types/outreach';

const gradeTones: Record<string, StatusTone> = { A: 'done', B: 'active', C: 'waiting', EXCLUDE: 'danger' };
const letterTones: Record<string, StatusTone> = {
  GENERATED: 'waiting',
  SENT: 'active',
  REPLIED: 'done',
  UNDELIVERED: 'danger',
  NO_EMAIL: 'danger',
  FAILED: 'danger'
};

export const gradeTone = (grade: string): StatusTone => gradeTones[grade] ?? 'neutral';
export const letterTone = (stage: string): StatusTone => letterTones[stage] ?? 'neutral';

export const gradeSourceLabel: Record<string, string> = { RULE: '规则', AI: 'AI', MANUAL: '人工' };
export const yesNo: Record<string, string> = { yes: '是', no: '否', unclear: '不确定' };
export const socialNames: Record<string, string> = { linkedin: '领英', facebook: 'Facebook', instagram: 'Instagram' };

/** 后台任务（核验、写开发信）排队或进行中 */
export const isRunning = (status?: string) => status === 'PENDING' || status === 'RUNNING';

export function generateStepLabel(contact: Pick<OutreachContact, 'generate_status' | 'generate_step'>) {
  if (contact.generate_status === 'PENDING') return '排队中';
  return contact.generate_step === 'RESEARCH' ? '背调中' : '生成中';
}

/** 能否给这个联系人写新的开发信：有邮箱、公司没被排除也没标不合适、没有进行中的开发信 */
export function canWriteLetter(company: LeadCompanyDetail, contact: OutreachContact) {
  if (company.grade === 'EXCLUDE' || company.status === 'DISQUALIFIED') return false;
  if (!contact.email || isRunning(contact.generate_status)) return false;
  return !contact.sequence || ['COMPLETED', 'STOPPED'].includes(contact.sequence.status);
}

export function siteHref(url: string) {
  return /^https?:\/\//i.test(url) ? url : `https://${url}`;
}

type ScoreDim = NonNullable<LeadCompanyDetail['verify_result']['score']>['dims'][number];

export function dimPoints(dim: ScoreDim) {
  if (dim.points !== null) return String(dim.points);
  return dim.key === 'credit' ? '待补充' : '证据不足';
}

export const dimWidth = (dim: ScoreDim) => `${dim.points === null ? 0 : (dim.points / dim.weight) * 100}%`;
