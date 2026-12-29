import { describe, expect, it, vi } from 'vitest';
import type { MaterialIssueStatus } from '@/types/materialIssue';
import { fixSteps } from './fix-steps';

const first = (status: MaterialIssueStatus, canEdit = true, reason?: string) =>
  fixSteps({ issue: { status, created_by: { id: 'e1', name: '主任甲' } }, canEdit, reason }, vi.fn())[0]!;

describe('教我改领料单', () => {
  it('退回的写明原因，带去修改；草稿也能改', () => {
    expect(first('RETURNED', true, '数量多了').text).toBe('仓库退回的原因：数量多了');
    expect(first('RETURNED', true, '数量多了').tip).toContain('修改领料单');
    expect(first('DRAFT').text).toContain('可以改');
  });

  it('改不了的说清该找谁', () => {
    expect(first('PENDING_REVIEW').tip).toContain('退回修改');
    expect(first('ISSUED').tip).toContain('登记退料');
    expect(first('RETURNED', false).tip).toContain('主任甲');
  });
});
