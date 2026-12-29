import { describe, expect, it } from 'vitest';
import type { WorkReport } from '@/types/workshopReporting';
import { currentStep, guideContext } from '@/test/guide';
import { fixSteps } from './fix-steps';
import type { FixState } from './fix-steps';

const report = {
  id: 'r1',
  production_date: '2026-12-28',
  line_count: 3,
  can_delete: true,
  production_task: { task_number: 'HT1' }
} as WorkReport;
const step = (extra: Partial<FixState> = {}, ...settled: string[]) =>
  currentStep(
    fixSteps({ mode: 'edit', report, canEdit: true, deleting: false, reason: '', ...extra }, guideContext(...settled))
  );

describe('教我改报工、删报工', () => {
  it('先确认是哪一次，再点编辑或删除', () => {
    expect(step().text).toContain('点要改的那一次报工');
    expect(step().tip).toContain('「HT1」2026-12-28 报的，共 3 条');
    expect(step({}, 'picked:r1').text).toBe('点「编辑」。');
    expect(step({ mode: 'delete' }, 'picked:r1').text).toBe('点「删除」。');
    expect(step({ report: { ...report, id: 'r2' } }, 'picked:r1').text).toContain('那一次报工');
  });

  it('删除要写原因，写了才让确认', () => {
    const deleting = { mode: 'delete', deleting: true } as const;
    expect(step(deleting).text).toContain('为什么删');
    expect(step({ ...deleting, reason: '报重了' }).text).toContain('确认删除');
  });

  it('没有记录、没有权限时说清楚', () => {
    expect(step({ report: null }).text).toContain('没有报工记录');
    expect(step({ mode: 'delete', report: { ...report, can_delete: false } }, 'picked:r1').text).toContain('你删不了');
  });
});
