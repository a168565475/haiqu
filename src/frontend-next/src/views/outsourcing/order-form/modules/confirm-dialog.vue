<script setup lang="ts">
import { computed } from 'vue';
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import FactList from '@/components/page/fact-list.vue';
import { useTubeOrderFormContext } from '../form-context';
import ConfirmGroups from './confirm-groups.vue';
import ConfirmLines from './confirm-lines.vue';
import ConfirmPowder from './confirm-powder.vue';

/** 保存前核对：只列本次会提交的行 */
const {
  entry,
  orderName,
  dialog,
  pending,
  saving,
  task,
  product,
  combined,
  powderPlan,
  preparedGroups,
  entered,
  printPieces,
  partFlow,
  feesDeferred,
  factoryCount,
  totalText,
  totalArea,
  plannedAmount,
  save
} = useTubeOrderFormContext();

const facts = computed(() => [
  { label: '生产任务单', value: task.value?.task_number },
  {
    label: '产品',
    value: combined.value ? preparedGroups.value.map(group => group.label).join('、') : product.value?.label
  }
]);
const close = () => {
  dialog.value = '';
};
</script>

<template>
  <AppWindowDialog
    :model-value="dialog === 'confirm'"
    :title="`核对并保存${orderName}`"
    :width="1240"
    :show-close="!saving"
    :close-on-click-modal="!saving"
    :close-on-press-escape="!saving"
    @update:model-value="close"
  >
    <FactList class="confirm-facts mb-12px" :facts="facts" />
    <ConfirmPowder v-if="powderPlan" />
    <ConfirmGroups v-else-if="combined" />
    <ConfirmLines v-else />
    <p v-if="combined" class="mt-12px">共 {{ preparedGroups.length }} 个产品，计划外发 {{ totalText }}。</p>
    <p v-else class="mt-12px">
      本次 {{ entered.length }} {{ printPieces ? '种裁片' : '个部位' }}、{{ factoryCount }} 家加工厂，共
      <b>{{ totalText }}</b>
      <template v-if="!entry.cutting">
        ，喷塑总面积
        <b>{{ formatOutsourcingMoney(totalArea, '—') }} ㎡</b>
      </template>
      。
      <template v-if="feesDeferred">加工费暂缓。</template>
      <template v-else>
        计划加工金额
        <b>{{ formatOutsourcingMoney(plannedAmount) }} 元</b>
        。
      </template>
      <template v-if="!printPieces">每个部位只对应一家加工厂。</template>
      <template v-if="partFlow">加工费按实际回货数量计算。</template>
    </p>
    <p class="mt-8px text-secondary">
      保存后建立委外总单，计划量不等于实际发出数量。后续可分次外发、独立分次入库，回货不选择外发批次。
    </p>
    <template #footer>
      <ElButton :disabled="saving" @click="close">返回检查</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">{{ pending ? '核对本次提交' : '确认保存' }}</ElButton>
    </template>
  </AppWindowDialog>
</template>
