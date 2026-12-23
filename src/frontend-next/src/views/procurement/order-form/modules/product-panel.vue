<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PurchaseOrderBomOption } from '@/types/purchaseOrder';
import { useOrderFormContext } from '../form-context';
import { productColorText } from '../use-product-selection';

/** 第一步：勾选订单里要一起采购的产品；打样单只显示需求摘要 */
const {
  isSampleSource,
  source,
  sourceError,
  sourceLoading,
  saving,
  productRows,
  selectedBomIds,
  unstartedGroups,
  existingGroupLinks,
  handleProductSelection,
  fillUnstartedGroup,
  openExistingGroup
} = useOrderFormContext();

const bomNote = (option?: PurchaseOrderBomOption) =>
  option?.blockers?.map(item => item.message).join(' ') || option?.bom_status_display || '未建立';
</script>

<template>
  <PagePanel v-if="isSampleSource" title="打样采购需求" class="flex-none">
    <strong class="font-500">{{ source?.sample_request?.summary || '打样采购需求' }}</strong>
    <p class="mt-4px text-secondary" role="status">{{ sourceError || '采购需求来自仓库已确认的缺料明细' }}</p>
  </PagePanel>

  <PagePanel
    v-else
    title="本次采购的产品"
    :note="selectedBomIds.length ? `已选 ${selectedBomIds.length} 个` : ''"
    flush
    class="flex-none"
    data-testid="selected-production-product-list"
  >
    <template v-if="existingGroupLinks.length" #actions>
      <ElButton
        v-for="link in existingGroupLinks"
        :key="link.id"
        link
        type="primary"
        @click="openExistingGroup(link.blocker)"
      >
        {{ link.label }}
      </ElButton>
    </template>
    <div v-loading="sourceLoading" class="product-list">
      <template v-if="productRows.length">
        <div class="product-row is-heading">
          <span>选择</span>
          <span>产品编码</span>
          <span>货号</span>
          <span>产品名称</span>
          <span>规格</span>
          <span>颜色</span>
          <span>材质</span>
          <span>订单数量</span>
          <span>BOM状态</span>
        </div>
        <div
          v-for="{ product, option, available, checked } in productRows"
          :key="product.id"
          class="product-row is-option"
          :class="{ 'is-selected': checked, 'is-unavailable': !available }"
          :data-product-line-id="product.id"
          role="checkbox"
          :tabindex="available ? 0 : -1"
          :aria-label="`选择第${product.line_number}行：${product.product_name}，${productColorText(product)}`"
          :aria-checked="checked"
          :aria-disabled="!available"
          @click="handleProductSelection(option)"
          @keydown.enter.prevent="handleProductSelection(option)"
          @keydown.space.prevent="handleProductSelection(option)"
        >
          <span class="product-check" aria-hidden="true" />
          <span :title="product.product_code">{{ product.product_code || '—' }}</span>
          <span :title="product.item_number">{{ product.item_number || '—' }}</span>
          <span :title="product.product_name">{{ product.product_name || '—' }}</span>
          <span :title="product.specification_display ?? product.specification">
            {{ (product.specification_display ?? product.specification) || '—' }}
          </span>
          <span :title="productColorText(product)">{{ product.color_name || '—' }}</span>
          <span :title="product.material">{{ product.material || '—' }}</span>
          <span>{{ product.order_quantity }} {{ product.unit_name || product.unit_code }}</span>
          <span :title="bomNote(option)">
            <StatusTag :tone="available ? 'done' : 'neutral'" :label="option?.bom_status_display || '未建立'" />
          </span>
        </div>
      </template>
      <p v-else-if="!unstartedGroups.length" class="p-16px text-secondary">
        {{ sourceError || '暂无待采购产品明细。' }}
      </p>
      <div v-if="unstartedGroups.length" class="flex flex-wrap items-center gap-8px px-16px py-12px">
        <span class="text-secondary">已建需求、还没填写采购：</span>
        <ElButton
          v-for="pending in unstartedGroups"
          :key="pending.id"
          type="primary"
          plain
          data-testid="purchase-source-fill-existing"
          :disabled="saving || sourceLoading"
          @click="fillUnstartedGroup(pending.id)"
        >
          填写采购 · {{ pending.group_number }}{{ pending.products ? ` · ${pending.products}` : '' }}
        </ElButton>
      </div>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.product-list {
  min-height: 48px;
  overflow-x: auto;
}

.product-row {
  display: grid;
  min-width: 860px;
  min-height: 40px;
  grid-template-columns:
    48px minmax(90px, 1fr) minmax(80px, 0.85fr) minmax(140px, 1.5fr) minmax(110px, 1.15fr)
    minmax(80px, 0.85fr) minmax(64px, 0.7fr) 106px 88px;
  align-items: center;

  > span {
    overflow: hidden;
    padding: 0 8px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &.is-heading {
    min-height: 36px;
    color: var(--erp-color-text-secondary);
    background: var(--erp-color-subtle);

    > span:first-child {
      text-align: center;
    }
  }

  &.is-option {
    border-top: 1px solid var(--erp-color-border);
    cursor: pointer;

    &:hover {
      background: var(--erp-color-hover);
    }

    &:focus-visible {
      outline-offset: -2px;
    }
  }

  &.is-selected {
    background: var(--erp-color-selected);
  }

  &.is-unavailable {
    color: var(--erp-color-text-disabled);
    cursor: not-allowed;
  }
}

.product-check {
  position: relative;
  width: 16px;
  height: 16px;
  padding: 0;
  border: 1px solid var(--erp-color-control-border);
  border-radius: 3px;
  background: var(--erp-color-surface);
  justify-self: center;

  .is-selected > & {
    border-color: var(--erp-color-brand);
    background: var(--erp-color-brand);

    &::after {
      position: absolute;
      top: 1px;
      left: 4px;
      width: 5px;
      height: 9px;
      border: solid var(--erp-color-text-inverse);
      border-width: 0 2px 2px 0;
      transform: rotate(45deg);
      content: '';
    }
  }
}
</style>
