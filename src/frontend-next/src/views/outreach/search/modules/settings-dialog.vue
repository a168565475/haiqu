<script setup lang="ts">
import { ref } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BilingualSelect from '../../BilingualSelect.vue';
import SearchTermsDialog from '../../SearchTermsDialog.vue';
import { useSearchPageContext } from '../use-search-page';

defineProps<{ error: string }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ save: []; presets: [] }>();
const { form, dirty, canEdit, busy, countryOptions, productCatalog, buyerCatalog, owners, pinnedMarkets, nextAuto } =
  useSearchPageContext();

const termsOpen = ref(false);
</script>

<template>
  <AppWindowDialog v-model="visible" title="搜索设置" :width="860" :close-on-click-modal="false">
    <ElAlert v-if="error" class="mb-12px!" type="error" show-icon :closable="false" :title="error" />
    <ElForm label-position="top" :disabled="!canEdit" @submit.prevent>
      <h3 class="mb-8px font-600">搜什么</h3>
      <div class="grid grid-cols-3 gap-x-16px">
        <ElFormItem label="市场">
          <BilingualSelect v-model="form.markets" :options="countryOptions" show-code :pinned="pinnedMarkets" />
        </ElFormItem>
        <ElFormItem label="品类">
          <BilingualSelect v-model="form.products" :options="productCatalog" allow-create />
        </ElFormItem>
        <ElFormItem label="买家类型">
          <BilingualSelect v-model="form.buyer_types" :options="buyerCatalog" allow-create />
        </ElFormItem>
      </div>
      <ElFormItem label="排除的网站" class="is-tall">
        <ElSelect
          v-model="form.exclude_domains"
          multiple
          filterable
          allow-create
          default-first-option
          collapse-tags
          :max-collapse-tags="30"
          placeholder="输入域名后按回车"
        />
      </ElFormItem>
      <ElFormItem label="在合作客户（不发超级开发信）" class="is-tall">
        <ElSelect
          v-model="form.active_customers"
          multiple
          filterable
          allow-create
          default-first-option
          collapse-tags
          :max-collapse-tags="30"
          placeholder="输入网址后按回车"
        />
      </ElFormItem>

      <h3 class="mb-8px mt-4px font-600">每次搜多少</h3>
      <div class="flex flex-wrap gap-x-24px">
        <ElFormItem label="每个国家最多找（家）">
          <ElInputNumber v-model="form.companies_per_search" class="w-136px!" :min="1" :max="30" />
        </ElFormItem>
        <ElFormItem label="一次最多选（个国家）">
          <ElInputNumber v-model="form.max_markets_per_search" class="w-136px!" :min="1" :max="20" />
        </ElFormItem>
        <ElFormItem label="同一组合不重复搜（天内）">
          <ElInputNumber v-model="form.repeat_after_days" class="w-136px!" :min="1" :max="365" />
        </ElFormItem>
      </div>

      <h3 class="mb-8px mt-4px font-600">背调</h3>
      <div class="flex flex-wrap gap-x-24px">
        <ElFormItem label="每人每天最多（家）">
          <ElInputNumber v-model="form.research_daily_limit" class="w-136px!" :min="1" :max="200" />
        </ElFormItem>
        <ElFormItem label="新的 A 级客户自动查">
          <ElSwitch v-model="form.research_auto_enabled" aria-label="自动背调新的 A 级客户" />
        </ElFormItem>
        <ElFormItem label="自动查每天最多（家）">
          <ElInputNumber
            v-model="form.research_auto_daily_limit"
            class="w-136px!"
            aria-label="自动背调每天最多几家"
            :min="1"
            :max="200"
            :disabled="!form.research_auto_enabled || !canEdit"
          />
        </ElFormItem>
      </div>

      <h3 class="mb-8px mt-4px font-600">自动搜索</h3>
      <div class="flex flex-wrap items-end gap-x-24px">
        <ElFormItem label="开启"><ElSwitch v-model="form.auto_enabled" aria-label="开启自动搜索" /></ElFormItem>
        <ElFormItem label="每天（次）">
          <ElInputNumber
            v-model="form.auto_searches_per_day"
            class="w-136px!"
            :min="0"
            :max="200"
            :disabled="!form.auto_enabled || !canEdit"
          />
        </ElFormItem>
        <ElFormItem label="找到的客户归谁">
          <ElSelect v-model="form.owner_id" class="w-176px!" clearable filterable placeholder="没有负责人">
            <ElOption v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="下一次">{{ nextAuto }}</ElFormItem>
      </div>
    </ElForm>
    <template #footer>
      <div class="flex justify-end gap-8px">
        <div class="mr-auto flex gap-8px">
          <ElButton :disabled="!canEdit" @click="termsOpen = true">当地语言词</ElButton>
          <ElButton :disabled="!canEdit" @click="emit('presets')">现成指令</ElButton>
        </div>
        <template v-if="canEdit">
          <ElButton @click="visible = false">取消</ElButton>
          <ElButton type="primary" :loading="busy === 'settings'" :disabled="!dirty" @click="emit('save')">
            保存
          </ElButton>
        </template>
        <ElButton v-else @click="visible = false">关闭</ElButton>
      </div>
    </template>
  </AppWindowDialog>
  <SearchTermsDialog v-model="termsOpen" :can-edit="canEdit" />
</template>

<style scoped lang="scss">
/* 窗口把下拉框固定成一行高，选项多的这一格要能换行 */
.is-tall :deep(.el-select__wrapper.el-select__wrapper.el-select__wrapper) {
  height: auto !important;
}
</style>
