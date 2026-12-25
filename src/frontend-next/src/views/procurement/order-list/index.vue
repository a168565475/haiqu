<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import GroupList from './modules/group-list.vue';
import OrderList from './modules/order-list.vue';
import TaskList from './modules/task-list.vue';
import { usePurchaseAccess } from './use-purchase-access';

/** 采购单、打样采购（?view=orders）和包材采购共用本页 */
const route = useRoute();
const packaging = computed(() => route.name === 'packaging-purchases');
const showingSamples = computed(() => route.query.view === 'orders');
const { canView, canAdd, canDelete } = usePurchaseAccess(packaging);
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看采购单</h1>
    <p class="text-secondary">请联系管理员开通“采购单查看”权限后重试。</p>
  </section>
  <GroupList v-else-if="packaging" :can-add="canAdd" :can-delete="canDelete" />
  <OrderList v-else-if="showingSamples" />
  <TaskList v-else />
</template>
