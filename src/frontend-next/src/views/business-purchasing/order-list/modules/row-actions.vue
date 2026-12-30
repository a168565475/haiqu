<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { ArrowDown } from '@element-plus/icons-vue';
import { fetchBizOrder, generateBizContract } from '@/api/businessPurchasing';
import type { OrderDetail, Versioned } from '@/types/businessPurchasing';
import OrderFlow from '../../order-detail/modules/order-flow.vue';
import { useOrderMenu } from '../../order-detail/modules/use-order-menu';
import type { MenuItem } from '../../order-detail/modules/use-order-menu';
import { bizError, useBizAccess } from '../../shared/biz-access';
import { removeOrder } from '../../shared/delete';
import { openAfterLoad } from '../../shared/open-after-load';

/** 列表一行的“操作”：点开才去读这张订单现在能办什么，和详情页的下拉一样，办完刷新列表 */
const props = defineProps<{ id: string; orderNo: string }>();
const emit = defineEmits<{ changed: [] }>();
const router = useRouter();
const access = useBizAccess();
const flow = useTemplateRef<InstanceType<typeof OrderFlow>>('flow');
const detail = ref<OrderDetail>();
const etag = ref('');
const error = ref('');

async function load() {
  error.value = '';
  try {
    const found = await fetchBizOrder(props.id);
    etag.value = found.etag;
    detail.value = found.data;
  } catch (cause) {
    detail.value = undefined;
    error.value = bizError(cause, '没读到，请重试。');
  }
}
function accept(result: Versioned<OrderDetail>) {
  etag.value = result.etag;
  detail.value = result.data;
  emit('changed');
}
async function stale() {
  ElMessage.warning('别人刚改过这张订单，已经刷新，请看过再操作。');
  await load();
  emit('changed');
}
const { working, run, download, groups } = useOrderMenu({
  order: () => detail.value,
  etag: () => etag.value,
  flow,
  accept,
  stale
});

const show = (next: 'check' | 'supplier') => {
  openAfterLoad.set(props.id, next);
  router.push({ name: 'biz-order-detail', params: { orderId: props.id } });
};
/** 还差内容的，去详情页看差什么 */
const generate = () =>
  run('generate', async () => {
    if (detail.value!.problems.length) {
      show('check');
      return;
    }
    accept(await generateBizContract(props.id, etag.value));
    ElMessage.success('合同已生成。');
  });

const others = computed<MenuItem[]>(() => {
  if (!access('change_bizorder')) return [];
  return [
    {
      key: 'copy',
      label: '复制',
      run: () => router.push({ name: 'biz-order-copy-create', params: { sourceId: props.id } })
    },
    {
      key: 'delete',
      label: '删除',
      danger: true,
      run: async () => {
        if (await removeOrder(props.id)) emit('changed');
      }
    }
  ];
});
const menu = computed(() => [...groups.value, others.value].filter(rows => rows.length));

/** 每次点开都重新读，免得别人已经办过了 */
async function open(visible: boolean) {
  if (!visible) return;
  detail.value = undefined;
  await nextTick();
  await load();
}
</script>

<template>
  <ElDropdown
    trigger="click"
    placement="bottom-end"
    max-height="460px"
    @visible-change="open"
    @command="(action: () => void) => action()"
  >
    <ElButton size="small" :loading="Boolean(working)" :aria-label="`操作 ${orderNo}`">
      操作
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-if="error" disabled>{{ error }}</ElDropdownItem>
        <ElDropdownItem v-else-if="!detail" disabled>正在读取…</ElDropdownItem>
        <template v-for="(rows, group) in detail ? menu : []" :key="group">
          <ElDropdownItem
            v-for="(item, index) in rows"
            :key="item.key"
            :command="item.run"
            :divided="group > 0 && index === 0"
            :class="{ 'text-danger!': item.danger }"
          >
            {{ item.label }}
          </ElDropdownItem>
        </template>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <OrderFlow
    v-if="detail"
    ref="flow"
    :order="detail"
    :etag="etag"
    :busy="working"
    :line="false"
    @changed="accept"
    @stale="stale"
    @supplier="show('supplier')"
    @generate="generate"
    @download="download"
  />
</template>
