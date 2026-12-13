<script setup lang="ts">
// 国家 / 品类 / 买家类型下拉：下拉里显示「中文 英文 代码」，选中后框里显示英文；多选时只显示第一个 + 数量。
import { computed, ref } from 'vue'

export interface BilingualOption {
  value: string
  en?: string
  zh?: string
  group?: string
}

const props = withDefaults(defineProps<{
  options: BilingualOption[]
  multiple?: boolean
  allowCreate?: boolean
  limit?: number
  showCode?: boolean
  pinned?: string[]
  pinnedLabel?: string
  placeholder?: string
  clearable?: boolean
  disabled?: boolean
}>(), { multiple: true, allowCreate: false, limit: 0, showCode: false, pinned: () => [], pinnedLabel: '常用', placeholder: '', clearable: true, disabled: false })

const model = defineModel<string[] | string>({ required: true })
const query = ref('')

const english = (option: BilingualOption) => option.en || option.value

// 已选但不在选项里的（自己输入的词）也要能显示
const allOptions = computed<BilingualOption[]>(() => {
  const known = new Set(props.options.map(option => option.value.toLowerCase()))
  const picked = Array.isArray(model.value) ? model.value : model.value ? [model.value] : []
  const extra = picked.filter(value => !known.has(value.toLowerCase())).map(value => ({ value, group: '自己输入' }))
  return [...props.options, ...extra]
})

const groups = computed(() => {
  const q = query.value.trim().toLowerCase()
  const shown = allOptions.value.filter(option => !q
    || [option.value, option.en || '', option.zh || ''].some(text => text.toLowerCase().includes(q)))
  const pinned = new Set(props.pinned)
  const result: { label: string; options: BilingualOption[] }[] = []
  const add = (label: string, option: BilingualOption) => {
    let group = result.find(item => item.label === label)
    if (!group) { group = { label, options: [] }; result.push(group) }
    group.options.push(option)
  }
  if (pinned.size) shown.filter(option => pinned.has(option.value)).forEach(option => add(props.pinnedLabel, option))
  shown.filter(option => !pinned.has(option.value)).forEach(option => add(option.group || (pinned.size ? '全部' : ''), option))
  return result
})

function filter(value: string) {
  query.value = value
}
</script>

<template>
  <el-select
    v-model="model" :multiple="multiple" filterable :filter-method="filter" :allow-create="allowCreate" default-first-option
    :multiple-limit="limit" :collapse-tags="multiple" collapse-tags-tooltip :max-collapse-tags="1" :placeholder="placeholder"
    :clearable="clearable" :disabled="disabled" style="width: 100%" @visible-change="(open: boolean) => !open && filter('')"
  >
    <template v-for="group in groups" :key="group.label">
      <el-option-group v-if="group.label" :label="group.label">
        <el-option v-for="option in group.options" :key="option.value" :label="english(option)" :value="option.value">
          <span class="zh">{{ option.zh }}</span><span class="en">{{ english(option) }}</span><span v-if="showCode" class="code">{{ option.value }}</span>
        </el-option>
      </el-option-group>
      <template v-else>
        <el-option v-for="option in group.options" :key="option.value" :label="english(option)" :value="option.value">
          <span class="zh">{{ option.zh }}</span><span class="en">{{ english(option) }}</span><span v-if="showCode" class="code">{{ option.value }}</span>
        </el-option>
      </template>
    </template>
  </el-select>
</template>

<style scoped>
.zh { display: inline-block; min-width: 84px; margin-right: 10px; }
.en { color: var(--erp-color-text-secondary); }
.code { float: right; margin-left: 12px; font-size: 12px; color: var(--erp-color-text-secondary); }
</style>
