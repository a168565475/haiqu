<script setup lang="ts">
import { computed } from 'vue';
import BilingualSelect from '../../BilingualSelect.vue';
import type { useGuidedSearch } from '../use-guided-search';
import { useSearchPageContext } from '../use-search-page';
import GuidedChoices from './guided-choices.vue';

const ALL_PRODUCTS = 'all products';

const props = defineProps<{ guided: ReturnType<typeof useGuidedSearch>; maxMarkets: number }>();
const { page, busy, countryOptions, productCatalog, buyerCatalog, pinnedMarkets } = useSearchPageContext();
const { guidedForm: form, presets, options, missing, writing, sentence, choosePreset, fillFromSentence } = props.guided;

const products = computed({
  get: () => form.products,
  // “全部户外休闲用品”展开成搜索设置里的品类，不要的可以再点掉
  set: words => {
    form.products = words.includes(ALL_PRODUCTS) ? [...(page.value?.settings.products ?? [])] : words;
  }
});
const productOptions = computed(() => [{ value: ALL_PRODUCTS, zh: '全部户外休闲用品' }, ...productCatalog.value]);
const countText = computed(() => (form.markets.length > 1 ? '每个国家帮我找' : '帮我找'));
</script>

<template>
  <div class="guided-form">
    <div v-if="writing" class="line">
      <ElInput
        v-model="sentence"
        class="field"
        aria-label="自己写一句"
        maxlength="500"
        placeholder="例如：帮我找 50 家俄罗斯排名靠前的折叠椅品牌商"
        @keyup.enter="sentence.trim() && !busy && fillFromSentence()"
      />
      <ElButton
        type="primary"
        plain
        :loading="busy === 'sentence'"
        :disabled="!sentence.trim() || Boolean(busy)"
        @click="fillFromSentence"
      >
        填进下面
      </ElButton>
    </div>

    <ElRadioGroup :model-value="form.preset" aria-label="现成指令" @update:model-value="choosePreset($event as string)">
      <ElRadioButton v-for="item in presets" :key="item.id" :value="item.id">{{ item.name }}</ElRadioButton>
    </ElRadioGroup>

    <div class="line">
      <span>{{ countText }}</span>
      <ElInputNumber
        v-model="form.count"
        class="w-120px!"
        aria-label="每个国家找几家"
        :min="1"
        :max="options?.max_per_country"
        :value-on-clear="1"
        step-strictly
      />
      <span>家</span>
      <BilingualSelect
        v-model="form.markets"
        class="field"
        :class="{ 'is-missing': missing.markets }"
        aria-label="国家"
        :options="countryOptions"
        show-code
        :limit="maxMarkets"
        :pinned="pinnedMarkets"
        placeholder="选择国家"
      />
      <span>的</span>
      <BilingualSelect
        v-model="form.buyer_types"
        class="field"
        aria-label="买家类型"
        :options="buyerCatalog"
        allow-create
        placeholder="不限买家类型"
      />
    </div>

    <div class="line">
      <span>主推</span>
      <BilingualSelect
        v-model="products"
        class="field"
        :class="{ 'is-missing': missing.products }"
        aria-label="主推品类"
        :options="productOptions"
        allow-create
        placeholder="选择或输入"
      />
      <span>规模</span>
      <ElSelect v-model="form.size" class="w-150px!" aria-label="规模">
        <ElOption v-for="item in options?.sizes" :key="item.value" :label="item.label" :value="item.value" />
      </ElSelect>
    </div>

    <div class="line">
      <span>客户痛点</span>
      <GuidedChoices
        v-model="form.pains"
        class="field"
        aria-label="客户痛点"
        :options="options?.pains ?? []"
        placeholder="不限"
      />
    </div>

    <div class="line">
      <span>从</span>
      <GuidedChoices
        v-model="form.directions"
        class="field"
        :class="{ 'is-missing': missing.directions }"
        aria-label="搜索方向"
        :options="options?.directions ?? []"
        placeholder="选择搜索方向"
      />
      <span>里找</span>
    </div>

    <div class="line">
      <span>补充</span>
      <ElInput v-model="form.note" class="field" aria-label="补充" maxlength="300" />
    </div>

    <dl v-if="options?.conditions.length" class="line">
      <dt>我们的条件</dt>
      <dd v-for="item in options.conditions" :key="item.label">
        <span class="mr-8px text-secondary">{{ item.label }}</span>
        {{ item.text }}
      </dd>
    </dl>
  </div>
</template>

<style scoped lang="scss">
.guided-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;

  > span,
  > dt {
    flex: none;
  }

  > dd {
    margin-right: 16px;
  }
}

.field {
  flex: 1 1 200px;
  width: auto !important;
}

.is-missing :deep(.el-select__wrapper) {
  box-shadow: 0 0 0 1px var(--el-color-danger) inset;
}
</style>
