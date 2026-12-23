import { ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import { apiErrorMessage } from '@/utils/api-error';

export const errorStatus = (error: unknown) => (isAxiosError(error) ? error.response?.status : undefined);

/** 保存失败：版本冲突和无权限弹窗说明，其余返回一句话由窗口显示 */
export async function writeErrorText(error: unknown, fallback: string, reload: () => Promise<unknown>) {
  const status = errorStatus(error);
  if (status === 412) {
    await ElMessageBox.alert('数据已被其他管理员修改，请刷新后重新操作。', '并发编辑冲突', {
      type: 'warning',
      confirmButtonText: '刷新配置'
    });
    await reload();
    return '';
  }
  if (status === 428) return '缺少版本信息，请刷新页面后重试';
  if (status === 403) {
    await ElMessageBox.alert('当前账号没有配置管理权限，请联系管理员授权。', '无配置权限', {
      type: 'warning',
      confirmButtonText: '我知道了'
    });
    return '';
  }
  return apiErrorMessage(error, { fallback });
}
