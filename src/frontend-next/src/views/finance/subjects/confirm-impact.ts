import { ElMessageBox } from 'element-plus';
import type { FinanceSubject } from '@/types/financeSubjects';

/** 改名或启停会影响下面所有完整路径，先说明影响范围再保存；没有影响时直接通过 */
export async function confirmImpact(current: FinanceSubject, name: string, nextStatus: string) {
  const notes: string[] = [];
  if (name !== current.name) {
    const path = [...current.path_names.slice(0, -1), name].join(' / ');
    notes.push(`当前路径将从“${current.full_path}”变为“${path}”，影响 ${current.affected_path_count} 条完整路径。`);
  }
  if (nextStatus !== current.status) {
    const action = nextStatus === 'INACTIVE' ? '停用' : '启用';
    notes.push(`${action}影响 ${current.affected_path_count} 条完整路径；下级自身状态保持不变。`);
  }
  if (!notes.length) return true;
  try {
    await ElMessageBox.confirm(notes.join(' '), '确认科目变更', {
      confirmButtonText: '确认',
      cancelButtonText: '继续编辑',
      type: 'warning'
    });
    return true;
  } catch {
    return false;
  }
}
