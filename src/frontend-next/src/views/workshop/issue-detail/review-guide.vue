<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import FormGuide from '@/components/guide/form-guide.vue';
import type { GuideContext } from '@/components/guide/guide-context';
import { guideState } from '@/components/guide/guide-start';
import { reviewGuide } from '../issue-list/review-guide';
import { reviewPhases, reviewSteps } from './review-steps';
import type { IssueDetail } from './review-steps';

/** “教我发料”：点了才加载 */
const props = defineProps<{ detail: IssueDetail; shortage: string }>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const { loading, acting, issued, returned } = props.detail;

const paused = computed(() => loading.value || acting.value);
const notice = () =>
  returned.value
    ? { title: '已经退回车间', message: '库存没有动。车间改好以后会重新交上来。' }
    : { title: '发料办好了', message: '库存已经扣掉。这张单在「车间领料」里能查到。' };
const steps = (guide: GuideContext) => reviewSteps(props.detail, props.shortage, guide);
const open = (issueId: string) =>
  router.push({ name: 'material-issue-detail', params: { issueId }, state: guideState });
</script>

<template>
  <FormGuide
    :steps="steps"
    :phases="reviewPhases"
    :paused="paused"
    :finished="() => issued || returned"
    :notice="notice"
    :docs="reviewGuide"
    @pick="open"
    @close="emit('close')"
  />
</template>
