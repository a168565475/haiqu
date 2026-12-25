<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import PageState from '@/components/page/page-state.vue';
import { apiErrorMessage } from '../order-form/order-form-error';

/** 旧链接只有采购单内部编号，查到是哪张任务单后转到新页面 */
const route = useRoute();
const router = useRouter();
const error = ref('');
const loading = ref(true);

async function open() {
  loading.value = true;
  error.value = '';
  try {
    const { data } = await fetchVersionedPurchaseGroup(String(route.params.id));
    await router.replace({
      name: 'purchase-task-order',
      params: { taskId: data.production_task_id },
      query: route.query.assistant_draft ? { assistant_draft: route.query.assistant_draft } : {}
    });
  } catch (cause) {
    error.value = apiErrorMessage(cause, '采购单读取失败，请从采购单列表打开。');
  } finally {
    loading.value = false;
  }
}

onMounted(open);
</script>

<template>
  <PageState :loading="loading" :error="error" error-title="采购单打不开" @retry="open"><span></span></PageState>
</template>
