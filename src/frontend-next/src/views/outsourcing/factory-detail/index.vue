<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchOutsourcingFactory, fetchOutsourcingFactoryOptions, updateOutsourcingFactory } from '@/api/outsourcing';
import { fetchUnifiedOutsourcingOrders, unifiedOutsourcingDetailPath } from '@/api/unifiedOutsourcing';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDate, formatQuantity } from '@/utils/format';
import FactoryFormDialog from '@/components/outsourcing/FactoryFormDialog.vue';
import DetailHeader from '@/components/page/detail-header.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { useAuthStore } from '@/stores/auth';
import type { OutsourcingCraftOption, OutsourcingFactory, OutsourcingFactoryInput } from '@/types/outsourcing';
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';
import RelatedOrders from './modules/related-orders.vue';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const allowed = (permission: string) => Boolean(auth.user?.is_superuser || auth.hasPermission(permission));
const canChange = computed(() => allowed('outsourcing.change_outsourcingfactory'));
const canViewOrders = computed(() => allowed('outsourcing.view_outsourcingorder'));
const factoryId = computed(() => String(route.params.factoryId || ''));
const listPath = '/workshop/outsourcing/factories';

const factory = ref<OutsourcingFactory | null>(null);
const crafts = ref<OutsourcingCraftOption[]>([]);
const etag = ref('');
const loading = ref(false);
const errorMessage = ref('');

const relatedOrders = ref<UnifiedOutsourcingOrder[]>([]);
const relatedTotal = ref(0);
const relatedPage = ref(1);
const relatedPageSize = ref(20);
const relatedLoading = ref(false);
const relatedError = ref('');
let latestRelated = 0;

const facts = computed(() => {
  const current = factory.value;
  if (!current) return [];
  return [
    [
      { label: '外协工序', value: current.crafts.map(craft => craft.name).join('、') },
      { label: '加工类型', value: current.processing_type },
      { label: '预产量', value: formatQuantity(current.estimated_output) },
      { label: '付款周期', value: current.payment_cycle_display }
    ],
    [
      { label: '联系人', value: current.contact_name },
      { label: '联系电话', value: current.contact_phone },
      { label: '地址', value: current.address }
    ],
    [
      { label: '备注', value: current.remark },
      { label: '创建时间', value: formatDate(current.created_at) },
      { label: '更新时间', value: formatDate(current.updated_at) }
    ]
  ];
});

async function loadRelatedOrders() {
  if (!canViewOrders.value) return;
  latestRelated += 1;
  const current = latestRelated;
  relatedLoading.value = true;
  relatedError.value = '';
  try {
    const orders = await fetchUnifiedOutsourcingOrders({
      factory_id: factoryId.value,
      page: relatedPage.value,
      page_size: relatedPageSize.value
    });
    if (current !== latestRelated) return;
    relatedOrders.value = orders.data;
    relatedTotal.value = orders.meta.total;
  } catch (cause) {
    if (current !== latestRelated) return;
    relatedOrders.value = [];
    relatedTotal.value = 0;
    relatedError.value = apiErrorMessage(cause, { fallback: '关联外发单加载失败。' });
  } finally {
    if (current === latestRelated) relatedLoading.value = false;
  }
}

async function load() {
  loading.value = true;
  errorMessage.value = '';
  try {
    const [detail, options] = await Promise.all([
      fetchOutsourcingFactory(factoryId.value),
      fetchOutsourcingFactoryOptions()
    ]);
    factory.value = detail.data;
    etag.value = detail.etag;
    crafts.value = options.crafts;
    await loadRelatedOrders();
  } catch (cause) {
    factory.value = null;
    relatedOrders.value = [];
    relatedTotal.value = 0;
    errorMessage.value = apiErrorMessage(cause, { fallback: '加工厂详情加载失败，请稍后重试。' });
  } finally {
    loading.value = false;
  }
}

function changePage(page: number, size: number) {
  relatedPage.value = size === relatedPageSize.value ? page : 1;
  relatedPageSize.value = size;
  loadRelatedOrders();
}

const dialogVisible = ref(false);
const saving = ref(false);

async function save(payload: OutsourcingFactoryInput) {
  if (!factory.value) return;
  saving.value = true;
  try {
    const result = await updateOutsourcingFactory(factory.value.id, payload, etag.value);
    factory.value = result.data;
    etag.value = result.etag;
    dialogVisible.value = false;
    ElMessage.success('加工厂已更新。');
    await load();
  } catch (cause) {
    ElMessage.error(apiErrorMessage(cause, { fallback: '加工厂保存失败，请刷新后重试。' }));
  } finally {
    saving.value = false;
  }
}

const openOrder = (row: UnifiedOutsourcingOrder) => router.push(unifiedOutsourcingDetailPath(row));

onMounted(load);
</script>

<template>
  <PageState :loading="loading" :error="errorMessage" error-title="加工厂详情加载失败" @retry="load">
    <template #actions><ElButton @click="router.push(listPath)">返回列表</ElButton></template>
    <div v-if="factory" class="flex-col gap-12px">
      <DetailHeader :title="factory.name">
        <template #actions>
          <ElButton @click="router.push(listPath)">返回列表</ElButton>
          <ElButton v-if="canChange" type="primary" @click="dialogVisible = true">编辑</ElButton>
        </template>
      </DetailHeader>
      <PagePanel title="加工厂信息">
        <div class="grid grid-cols-3 gap-32px">
          <FactList v-for="(group, index) in facts" :key="index" :facts="group" />
        </div>
      </PagePanel>
      <PagePanel title="关联外发单" :note="canViewOrders ? `共 ${relatedTotal} 条` : ''" flush>
        <p v-if="!canViewOrders" class="p-16px text-secondary">暂无外发单查看权限，加工厂基础信息仍可查看。</p>
        <RelatedOrders
          v-else
          :rows="relatedOrders"
          :total="relatedTotal"
          :page="relatedPage"
          :page-size="relatedPageSize"
          :loading="relatedLoading"
          :error="relatedError"
          @retry="loadRelatedOrders"
          @open="openOrder"
          @page="changePage"
        />
      </PagePanel>
      <FactoryFormDialog
        v-model="dialogVisible"
        mode="edit"
        :factory="factory"
        :crafts="crafts"
        :saving="saving"
        @submit="save"
      />
    </div>
  </PageState>
</template>
