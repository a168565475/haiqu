import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { workshopTrainingAvailable } from '@/api/workshopTraining';
import { useAuthStore } from '@/stores/auth';
import type { PlanList } from './use-plan-list';

/** 新手引导入口：只在本车间已开通练习时显示 */
export function useTrainingEntry({ config, planCategories }: Pick<PlanList, 'config' | 'planCategories'>) {
  const router = useRouter();
  const auth = useAuthStore();
  const showTraining = ref(false);

  const trainingWorkshop = computed(() => {
    const { category } = config.value;
    if (!auth.identityReady || !planCategories.value?.includes(category) || '__HQ_TRAINING__' in window) {
      return undefined;
    }
    return category === 'CUTTING' ? 'SEWING' : category;
  });

  watch(
    [trainingWorkshop, () => auth.identityRequestGeneration],
    async ([workshop], _previous, cleanup) => {
      showTraining.value = false;
      if (!workshop) return;
      const request = new AbortController();
      cleanup(() => request.abort());
      try {
        const available = await workshopTrainingAvailable(request.signal, workshop);
        if (!request.signal.aborted) showTraining.value = available;
      } catch (cause) {
        if (!request.signal.aborted) console.warn('未能读取作业计划的新手引导入口', cause);
      }
    },
    { immediate: true, flush: 'sync' }
  );

  function openTraining() {
    if (auth.user?.is_superuser) {
      router.push({
        name: 'workshop-training-data',
        query: { workshop: trainingWorkshop.value, device: 'desktop' }
      });
    } else {
      window.location.assign('/api/workshop-training/open/?device=desktop');
    }
  }

  return { showTraining, openTraining };
}
