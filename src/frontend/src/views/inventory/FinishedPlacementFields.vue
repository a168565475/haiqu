<script lang="ts">
import type { FinishedPlacement } from '@/types/finishedReceipts'
import type { InventoryOptions } from '@/types/inventory'

export function selectedFinishedLocation(options: InventoryOptions | undefined, placement: FinishedPlacement) {
 if (!options?.warehouses.some(w => w.id === placement.warehouseId && w.status === 'ACTIVE' && w.warehouse_type === 'FINISHED')
   || !options.zones.some(z => z.id === placement.zoneId && z.status === 'ACTIVE' && z.warehouse === placement.warehouseId)) return
 return options.locations.find(l => l.id === placement.locationId && l.status === 'ACTIVE'
   && l.warehouse_id === placement.warehouseId && l.zone === placement.zoneId)
}

export function validBoxQuantity(value: string) {
 return value === '' || (/^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0)
}
</script>

<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ placement: FinishedPlacement; options?: InventoryOptions; inline?: boolean }>()
const warehousesForPlacement = computed(() => props.options?.warehouses.filter(item =>
 item.warehouse_type === 'FINISHED' && item.status === 'ACTIVE') || [])
const zonesForPlacement = computed(() => props.options?.zones.filter(item =>
 item.status === 'ACTIVE' && item.warehouse === props.placement.warehouseId) || [])
const locationsForPlacement = computed(() => props.options?.locations.filter(item =>
 item.status === 'ACTIVE' && item.warehouse_id === props.placement.warehouseId && item.zone === props.placement.zoneId) || [])
const selectedPlacement = computed(() => selectedFinishedLocation(props.options, props.placement))
</script>

<template>
 <div class="fg-placement-controls" :class="{ inline }">
   <ElFormItem label="成品仓" required>
     <ElSelect v-model="placement.warehouseId" aria-label="成品仓" placeholder="选择成品仓" @change="placement.zoneId = ''; placement.locationId = ''">
       <ElOption v-for="item in warehousesForPlacement" :key="item.id" :label="item.warehouse_name" :value="item.id" />
     </ElSelect>
   </ElFormItem>
   <ElFormItem label="库区" required>
     <ElSelect v-model="placement.zoneId" aria-label="库区" placeholder="选择库区" :disabled="!placement.warehouseId" @change="placement.locationId = ''">
       <ElOption v-for="item in zonesForPlacement" :key="item.id" :label="item.zone_name" :value="item.id" />
     </ElSelect>
   </ElFormItem>
   <ElFormItem label="库位" required>
     <ElSelect v-model="placement.locationId" aria-label="库位" placeholder="选择库位" :disabled="!placement.zoneId" filterable>
       <ElOption v-for="item in locationsForPlacement" :key="item.id" :label="item.location_number" :value="item.id" />
     </ElSelect>
   </ElFormItem>
   <ElFormItem label="每箱数量（选填）">
     <ElInput v-model="placement.perBox" aria-label="每箱数量" inputmode="numeric" />
   </ElFormItem>
 </div>
 <p v-if="selectedPlacement?.remaining_box_slots != null" class="fg-helper">该库位剩余 {{ selectedPlacement.remaining_box_slots }} 箱位。</p>
</template>

<style scoped lang="scss">
.fg-placement-controls { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 20px; }
.fg-placement-controls.inline {
 grid-template-columns: repeat(4, minmax(0, 1fr));
 :deep(.el-form-item) { margin-bottom: 0; }
}
</style>
