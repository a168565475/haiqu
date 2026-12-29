<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Check } from '@element-plus/icons-vue';
import { useInboundFormContext } from '../form-context';
import type { PickBy } from '../use-receiving-pick';

/** 盖在表格上选材料或供应商，和丝印选裁片一样；可以多选 */
const { pick, applyPick } = useInboundFormContext();
const by = ref<PickBy>(pick.by.value);
const options = computed(() => pick.choices.value[by.value]);
/** 只有一样可选就先选上 */
const initial = () => (options.value.length === 1 ? [options.value[0]!.key] : []);
const chosen = ref<string[]>(pick.picked.value.length ? [...pick.picked.value] : initial());
/** 包材、塑料件、辅料分楼层；不点就是都看 */
const floor = ref(pick.floor.value);
const floors = computed(() => pick.floorChoices(by.value, chosen.value));
function confirm() {
  applyPick(by.value, chosen.value, floors.value.floors.length ? floor.value : '');
}
const tabs = computed(() =>
  [
    { value: 'MATERIAL' as const, label: '按材料' },
    { value: 'SUPPLIER' as const, label: '按供应商' }
  ].filter(tab => pick.choices.value[tab.value].length)
);

function changeBy() {
  chosen.value = by.value === pick.by.value ? [...pick.picked.value] : [];
}
function toggle(key: string) {
  chosen.value = chosen.value.includes(key) ? chosen.value.filter(item => item !== key) : [...chosen.value, key];
}
const cancel = () => {
  pick.panelOpen.value = false;
};

const panel = ref<HTMLElement>();
onMounted(() => panel.value?.focus({ preventScroll: true }));
</script>

<template>
  <div class="picker-mask">
    <section
      ref="panel"
      class="source-picker"
      role="dialog"
      aria-label="选择材料"
      tabindex="-1"
      @keydown.esc.stop="cancel"
    >
      <header class="flex flex-wrap items-center justify-between gap-12px">
        <h3 class="text-15px font-600">选择材料</h3>
        <ElRadioGroup v-if="tabs.length > 1" v-model="by" aria-label="选择方式" @change="changeBy">
          <ElRadioButton v-for="tab in tabs" :key="tab.value" :value="tab.value">{{ tab.label }}</ElRadioButton>
        </ElRadioGroup>
      </header>
      <div class="picker-options">
        <button
          v-for="item in options"
          :key="item.key"
          type="button"
          class="picker-option"
          :aria-pressed="chosen.includes(item.key)"
          @click="toggle(item.key)"
        >
          <span class="min-w-0 truncate font-500" :title="item.label">{{ item.label }}</span>
          <span class="picker-note">{{ item.note }}</span>
          <ElIcon class="picker-check" aria-hidden="true"><Check /></ElIcon>
        </button>
      </div>
      <div v-if="floors.floors.length" class="flex flex-wrap items-center gap-8px" role="group" aria-label="楼层">
        <span class="text-secondary">{{ floors.kinds }}只看</span>
        <button
          v-for="item in floors.floors"
          :key="item.name"
          type="button"
          class="picker-option w-160px"
          :aria-pressed="floor === item.name"
          @click="floor = floor === item.name ? '' : item.name"
        >
          <span class="font-500">{{ item.name }}</span>
          <span class="picker-note">待收 {{ item.waiting }}</span>
          <ElIcon class="picker-check" aria-hidden="true"><Check /></ElIcon>
        </button>
        <span v-if="floor && floors.unplaced" class="text-secondary">
          没选过位置的 {{ floors.unplaced }} 样也会列出来
        </span>
      </div>
      <footer class="flex justify-end gap-8px">
        <ElButton @click="cancel">取消</ElButton>
        <ElButton class="ml-0!" type="primary" :disabled="!chosen.length" @click="confirm">确定</ElButton>
      </footer>
    </section>
  </div>
</template>

<style scoped lang="scss">
.picker-mask {
  position: absolute;
  inset: 0;
  z-index: 5;
  display: grid;
  place-items: center;
  padding: 12px;
  background: color-mix(in srgb, var(--erp-overlay-scrim-color) 36%, transparent);
}

.source-picker {
  display: flex;
  width: min(760px, 100%);
  max-height: 100%;
  flex-direction: column;
  gap: 16px;
  padding: 16px 20px;
  border: 1px solid var(--erp-color-border);
  border-radius: 8px;
  background: var(--erp-color-surface);
  outline: none;
}

.picker-options {
  display: grid;
  min-height: 0;
  grid-template-columns: repeat(auto-fill, minmax(208px, 1fr));
  gap: 8px;
  overflow: auto;
}

.picker-option {
  display: flex;
  min-width: 0;
  height: 44px;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
  font: inherit;
  text-align: left;
  cursor: pointer;

  &:hover,
  &[aria-pressed='true'] {
    border-color: var(--erp-color-brand);
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-brand);
    outline-offset: -2px;
  }
}

.picker-note {
  margin-left: auto;
  flex: none;
  color: var(--erp-color-text-secondary);
}

.picker-check {
  color: var(--erp-color-brand);
  visibility: hidden;
}

.picker-option[aria-pressed='true'] .picker-check {
  visibility: visible;
}
</style>
