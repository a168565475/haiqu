import { ref, watch } from 'vue';
import { workshopTrainingAvailable } from '@/api/workshopTraining';
import { useAuthStore } from '@/stores/auth';

/** 有练习权限的主管才显示“新手引导”；换账号后忽略上一个账号的迟到结果 */
export function useTrainingEntry() {
  const auth = useAuthStore();
  const showTraining = ref(false);

  watch(
    [() => auth.identityReady && auth.user?.id, () => auth.identityRequestGeneration],
    async ([userId], _previous, onCleanup) => {
      showTraining.value = false;
      if (!userId) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      try {
        const allowed = await workshopTrainingAvailable(request.signal);
        if (!request.signal.aborted) showTraining.value = allowed;
      } catch (cause) {
        // 引导入口读不到不影响工作台使用，只留一条日志
        // eslint-disable-next-line no-console
        if (!request.signal.aborted) console.warn('未能读取新手引导入口', cause);
      }
    },
    { immediate: true }
  );

  return showTraining;
}
