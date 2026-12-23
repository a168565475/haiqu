import { dueTone } from '@/views/workbench/WorkshopDirectorDisplay';

const classes: Record<string, string> = { late: 'text-danger', today: 'text-warning' };

/** 离排产期限的文字颜色 */
export const dueClass = (days: number) => classes[dueTone(days)] ?? '';
