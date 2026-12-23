import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';

export const IDENTITY_CHANGED = '身份尚未核验或已变化，请核验身份后重新打开本页。';

/** 查当前用户有没有提交后未确认结果的入库请求；有就必须能重新进入核对 */
export function usePendingReceipt() {
  let sourceKey = '';
  const owned = useIdentityOwnedStorage({
    storage: 'session',
    key: userId => `${sourceKey}:user:${userId}`,
    legacyKeys: () => [sourceKey]
  });

  function pendingReceipt(key: string): { pending?: boolean; reason?: string } {
    if (!owned.isCurrent()) return { reason: IDENTITY_CHANGED };
    sourceKey = key;
    try {
      if (owned.legacyExists()) {
        return {
          reason: '发现历史无主待核对记录，已原样隔离保留，请联系管理员人工核对，不能另建请求绕过。'
        };
      }
      return { pending: owned.read() !== null };
    } catch {
      // 无主或其他用户的记录不算当前用户待核对记录；存储不可读时关闭入口
      console.warn('无法读取当前用户待核对入库标记，入口已停用。');
      return { reason: '无法读取当前用户待核对记录，入口已停用，请联系管理员人工核对。' };
    }
  }

  return { owned, pendingReceipt };
}

export type PendingReceipt = ReturnType<typeof usePendingReceipt>;
