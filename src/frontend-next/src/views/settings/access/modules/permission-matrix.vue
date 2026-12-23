<script setup lang="ts">
import PermissionCell from '@/components/access/PermissionCell.vue';
import type { CatalogEntry } from '@/types/access';
import { useAccessContext } from '../access-context';
import { operationColumns } from '../access-text';

const { roleGrants, dialogs } = useAccessContext();
const { grants, moduleQuery, moduleFilter, moduleGroup, moduleOptions, moduleEntries, moduleState } = roleGrants;
const { visibleGroups, emptyPermissionMessage, grantsDisabled, stateOf, selectGrants } = roleGrants;
const { updateGrant, configureScope, showSpecial } = dialogs;

const entryOf = (entries: CatalogEntry[], action: string) => entries.find(entry => entry.action === action);
const specialCount = (entries: CatalogEntry[]) => entries.filter(entry => entry.action === 'special').length;
const isChecked = (event: Event) => (event.target as HTMLInputElement).checked;
</script>

<template>
  <div class="min-h-0 flex-col flex-1">
    <div class="flex-y-center flex-wrap gap-12px px-16px pb-10px">
      <ElSelect v-model="moduleGroup" class="w-160px!" aria-label="业务分区">
        <ElOption v-for="item in moduleOptions" :key="item.value" :value="item.value" :label="item.label" />
      </ElSelect>
      <ElInput
        v-model="moduleQuery"
        class="w-200px!"
        aria-label="搜索模块"
        placeholder="搜索模块，回车确认"
        clearable
        @keyup.enter="moduleFilter = moduleQuery"
        @clear="moduleFilter = ''"
      />
      <label
        class="flex-y-center gap-6px"
        :title="moduleGroup === 'all' ? '请先选择一个业务模块' : '选择本模块全部可用权限，包含专项操作及搜索未显示的行'"
      >
        <input
          type="checkbox"
          aria-label="本模块全选"
          :checked="moduleState.checked"
          :indeterminate.prop="moduleState.partial"
          :aria-checked="moduleState.ariaChecked"
          :disabled="grantsDisabled || moduleState.empty"
          @change="selectGrants(moduleEntries, isChecked($event))"
        />
        本模块全选
      </label>
      <span class="text-12px text-secondary">全选包含专项操作；已有数据范围保留，新增权限沿用单项勾选的默认范围。</span>
    </div>
    <div class="min-h-0 flex-1 overflow-auto border-t-1 border-line border-solid">
      <table class="access-matrix">
        <thead>
          <tr>
            <th scope="col" class="module-column">业务模块</th>
            <th v-for="column in operationColumns" :key="column.key" scope="col">{{ column.label }}</th>
            <th scope="col" class="special-column">专项操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="group in visibleGroups" :key="group.key">
            <td class="module-column">
              <label class="flex items-start gap-8px" title="全选本行权限，包含专项操作">
                <input
                  class="mt-4px"
                  type="checkbox"
                  :aria-label="`${group.name}本行全选`"
                  :checked="stateOf(group.entries).checked"
                  :indeterminate.prop="stateOf(group.entries).partial"
                  :aria-checked="stateOf(group.entries).ariaChecked"
                  :disabled="grantsDisabled || stateOf(group.entries).empty"
                  @change="selectGrants(group.entries, isChecked($event))"
                />
                <span class="min-w-0">
                  {{ group.name }}
                  <small class="block text-12px text-secondary">{{ group.moduleName }}</small>
                </span>
              </label>
            </td>
            <td v-for="column in operationColumns" :key="column.key">
              <PermissionCell
                v-if="entryOf(group.entries, column.key)"
                :entry="entryOf(group.entries, column.key)!"
                :grants="grants"
                :disabled="grantsDisabled"
                @change="updateGrant"
                @configure="configureScope"
              />
              <span v-else class="text-secondary">—</span>
            </td>
            <td class="special-column">
              <ElButton
                v-if="specialCount(group.entries)"
                size="small"
                type="primary"
                link
                @click="showSpecial(group.key)"
              >
                配置 {{ specialCount(group.entries) }}
              </ElButton>
              <span v-else class="text-secondary">—</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="!visibleGroups.length" class="access-empty p-48px text-center text-secondary">
        {{ emptyPermissionMessage }}
      </p>
    </div>
  </div>
</template>

<style scoped lang="scss">
.access-matrix {
  width: 100%;
  min-width: 1080px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  text-align: left;

  th,
  td {
    padding: 6px 12px;
    border-bottom: 1px solid var(--erp-color-border-subtle);
    background: var(--erp-color-surface);
  }

  th {
    position: sticky;
    z-index: 2;
    top: 0;
    height: 40px;
    background: var(--erp-color-subtle);
    font-weight: 500;
  }

  tbody tr:hover td {
    background: var(--erp-color-hover);
  }

  // 横向滚动时，模块名和专项操作始终看得见
  .module-column {
    position: sticky;
    z-index: 1;
    left: 0;
    width: 190px;
  }

  .special-column {
    position: sticky;
    z-index: 1;
    right: 0;
    width: 96px;
    text-align: center;
  }

  th.module-column,
  th.special-column {
    z-index: 3;
  }
}

input[type='checkbox'] {
  flex: none;
  accent-color: var(--erp-color-brand);
}
</style>
