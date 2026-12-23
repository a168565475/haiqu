<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { ReceiptPreview } from '@/types/internalReceipt'

const props = defineProps<{ zones: ReceiptPreview['zones']; disabled: boolean }>()
const zoneId = defineModel<string>({ required: true })
const warehouseId = ref('')
const warehouses = computed(() => Array.from(new Map(props.zones.flatMap(zone => zone.warehouse_id ? [[zone.warehouse_id, zone.warehouse] as const] : []))))
const options = computed(() => props.zones.filter(zone => zone.warehouse_id === warehouseId.value))

function changeWarehouse(id: string) {
  warehouseId.value = id
  zoneId.value = options.value.length === 1 ? options.value[0]!.id : ''
}
watch(() => props.zones, zones => {
  const saved = zones.find(zone => zone.id === zoneId.value)
  if (saved || props.disabled) warehouseId.value = saved?.warehouse_id || ''
  else changeWarehouse(warehouses.value.length === 1 ? warehouses.value[0]![0] : '')
}, { immediate: true })
</script>

<template>
  <label class="form-field required"><span>仓库</span>
    <ElSelect :model-value="warehouseId" aria-label="入库仓库" :placeholder="warehouses.length ? '请选择仓库' : '暂无可用仓库'"
      :disabled="disabled || !warehouses.length" @change="changeWarehouse">
      <ElOption v-for="[id, name] in warehouses" :key="id" :value="id" :label="name" />
    </ElSelect>
  </label>
  <label class="form-field required"><span>库区</span>
    <ElSelect v-model="zoneId" aria-label="入库库区" placeholder="请选择库区" :disabled="disabled || !warehouseId">
      <ElOption v-for="item in options" :key="item.id" :value="item.id" :label="item.name" />
    </ElSelect>
  </label>
</template>
