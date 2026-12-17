<script setup lang="ts">
defineProps<{
  products: {
    name?: string
    specification?: string
    color: string
    material: string
    quantity?: string
    voucher?: string
  }[]
  showQuantity?: boolean
  quantityLabel?: string
  showVoucher?: boolean
  colorMaterialOnly?: boolean
}>()
</script>

<template>
  <div class="product-details-scroll">
    <table aria-label="产品明细">
      <thead>
        <tr>
          <th v-if="!colorMaterialOnly" scope="col">产品</th>
          <th v-if="!colorMaterialOnly" scope="col">规格</th>
          <th scope="col">颜色</th>
          <th scope="col">材质</th>
          <th v-if="showQuantity" scope="col" :class="{ numeric: colorMaterialOnly || quantityLabel }">{{ quantityLabel || (colorMaterialOnly ? '数量' : '订单量') }}</th>
          <th v-if="showVoucher" scope="col">分款凭证号</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(product, index) in products" :key="index">
          <td v-if="!colorMaterialOnly">{{ product.name || '—' }}</td>
          <td v-if="!colorMaterialOnly">{{ product.specification || '—' }}</td>
          <td>{{ product.color || '—' }}</td>
          <td>{{ product.material || '—' }}</td>
          <td v-if="showQuantity" :class="{ numeric: colorMaterialOnly || quantityLabel }">{{ product.quantity || '—' }}</td>
          <td v-if="showVoucher">{{ product.voucher || '—' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
.product-details-scroll {
  width: max-content;
  max-width: calc(100vw - 48px);
  max-height: min(420px, calc(50vh - 40px));
  overflow: auto;
}
table {
  border-spacing: 0;
  font-size: 14px;
  line-height: 1.5;
  text-align: left;
  white-space: nowrap;
}
th, td { padding: 3px 16px 3px 0; }
th:last-child, td:last-child { padding-right: 0; }
.numeric { text-align: right; font-variant-numeric: tabular-nums; }
th {
  position: sticky;
  top: 0;
  background: var(--erp-tooltip-background);
  border-bottom: 1px solid var(--erp-tooltip-border);
  font-weight: 600;
}
</style>
