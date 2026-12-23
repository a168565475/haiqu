<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import GroupList from './modules/group-list.vue';
import OrderList from './modules/order-list.vue';
import { usePurchaseAccess } from './use-purchase-access';

/** 采购需求和包材采购共用本页；只有采购需求带 ?view=orders 时才列出单张采购订单 */
const route = useRoute();
const packaging = computed(() => route.name === 'packaging-purchases');
const showingGroups = computed(() => packaging.value || route.query.view !== 'orders');
const { canView, canAdd, canDelete } = usePurchaseAccess(packaging);
</script>

<template>
  <section v-if="!canView" class="h-full flex-col-center gap-12px">
    <h1 class="text-20px font-600">无权查看采购订单</h1>
    <p class="text-secondary">请联系管理员开通“采购订单查看”权限后重试。</p>
  </section>
  <GroupList v-else-if="showingGroups" :can-add="canAdd" :can-delete="canDelete" :packaging="packaging" />
  <OrderList v-else />
</template>
