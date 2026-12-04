<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { SewingGroupRecord, SewingMaterialDispatch, SewingMaterialOption } from '@/types/sewingPlanOperations'
import type { TubeFactory } from '@/types/tubeOutsourcing'
import { compactDecimal } from '@/utils/compactDecimal'

const props = defineProps<{ options: SewingMaterialOption[]; factories: TubeFactory[]; records: SewingGroupRecord[]; disabled: boolean }>()
const issuedQuantities = computed(() => {
  const totals = new Map<string, bigint>()
  for (const record of props.records) {
    if (record.record_kind !== 'DISPATCH') continue
    for (const material of record.materials) {
      const [whole, fraction = ''] = material.quantity.split('.')
      const quantity = BigInt(whole + fraction.padEnd(4, '0'))
      totals.set(material.material_key, (totals.get(material.material_key) ?? 0n) + quantity)
    }
  }
  return new Map(Array.from(totals, ([key, value]) => [key,
    compactDecimal(`${value / 10000n}.${String(value % 10000n).padStart(4, '0')}`)]))
})
interface MaterialEntry { id: number; source: SewingMaterialOption; factory: string; zone: string; quantity: string }
let sequence = 0
const rows = ref<MaterialEntry[]>([])
function newRow(source: SewingMaterialOption): MaterialEntry {
  return { id: ++sequence, source, factory: props.factories.length === 1 ? props.factories[0]!.id : '',
    zone: source.zones.length === 1 ? source.zones[0]!.zone_id : '', quantity: '' }
}
watch(() => props.options, options => { rows.value = options.map(newRow) }, { immediate: true })
function collect(): SewingMaterialDispatch[] {
  const result: SewingMaterialDispatch[] = []
  for (const row of rows.value) {
    const quantity = row.quantity.trim()
    if (!quantity || Number(quantity) === 0) continue
    const { source } = row
    const zone = source.zones.find(item => item.zone_id === row.zone)
    if (source.external_supply || source.blockers.length || !/^\d+(?:\.\d{1,4})?$/.test(quantity)
      || !props.factories.some(factory => factory.id === row.factory) || !zone || Number(quantity) > Number(zone.available_quantity)) {
      throw new Error(source.name + '：请核对实发数量、加工厂和来源库区库存。')
    }
    if (result.some(item => item.material_key === source.material_key && item.factory_id === row.factory && item.zone_id === row.zone)) {
      throw new Error(source.name + '：同一加工厂、库区的实发数请填在一行。')
    }
    result.push({ material_key: source.material_key, factory_id: row.factory, zone_id: row.zone, quantity })
  }
  return result
}
defineExpose({ collect })
</script>

<template>
  <section v-if="rows.length">
    <h3>整单共用辅料</h3>
    <div class="tube-detail-table-wrap"><table class="tube-detail-table plan-entry-table plan-material-table shared-material-table">
      <thead><tr><th>辅料</th><th>规格</th><th>材质</th><th>颜色</th><th>单位</th><th class="num">已外发</th><th class="num">可用库存</th><th class="num">本次实发</th><th>加工厂</th><th>来源库区</th><th></th></tr></thead>
      <tbody><tr v-for="(row, index) in rows" :key="row.id">
        <td>{{ row.source.name }}</td><td>{{ row.source.specification || '—' }}</td><td>{{ row.source.material || '—' }}</td><td>{{ row.source.color || '—' }}</td><td>{{ row.source.unit }}</td>
        <td class="num">{{ row.source.external_supply ? '—' : issuedQuantities.get(row.source.material_key) || '0' }}</td>
        <td v-if="row.source.external_supply || row.source.blockers.length" colspan="5">{{ row.source.external_supply ? '外供' : row.source.blockers.join('；') }}</td>
        <template v-else>
          <td class="num">{{ compactDecimal(row.source.available_stock) }}</td>
          <td class="num"><ElInput v-model="row.quantity" inputmode="decimal" :disabled="disabled" :aria-label="row.source.name + '辅料实发数量'" /></td>
          <td><ElSelect v-model="row.factory" :disabled="disabled" :aria-label="row.source.name + '辅料加工厂'" placeholder="选择加工厂"><ElOption v-for="factory in factories" :key="factory.id" :value="factory.id" :label="factory.name" /></ElSelect></td>
          <td><ElSelect v-model="row.zone" :disabled="disabled" :aria-label="row.source.name + '辅料库区'" placeholder="选择来源库区"><ElOption v-for="zone in row.source.zones" :key="zone.zone_id" :value="zone.zone_id" :label="[zone.warehouse_name, zone.zone_name].join(' / ') + '（' + compactDecimal(zone.available_quantity) + '）'" /></ElSelect></td>
          <td><ElButton link :disabled="disabled" @click="rows.splice(index+1,0,newRow(row.source))">分行</ElButton></td>
        </template>
      </tr></tbody>
    </table></div>
  </section>
</template>

<style scoped>
.shared-material-table { min-width: 1080px; }
.shared-material-table th, .shared-material-table td { padding: 8px 6px; white-space: normal; overflow-wrap: anywhere; }
.shared-material-table :deep(.el-input__inner) { text-align: center; }
</style>
