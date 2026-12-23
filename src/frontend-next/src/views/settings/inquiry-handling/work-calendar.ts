import type { InquiryHandlingSettings } from '@/api/inquiryHandlingSettings';

export const handlingStages = [
  { stage: 'ASSIGNMENT', note: '提交后未分配时开始，与首次回复同时计时' },
  { stage: 'FIRST_RESPONSE', note: '提交询盘后开始，转交不重置' },
  { stage: 'REQUIREMENT_CONFIRMATION', note: '首次回复完成后开始' },
  { stage: 'QUOTE_CREATION', note: '确认需求后开始' },
  { stage: 'QUOTE_DELIVERY', note: '创建报价后开始，正式发送后结束' },
  { stage: 'CUSTOMER_FOLLOW_UP', note: '每次实际跟进完成后开始下一轮' },
  { stage: 'POST_ACCEPTANCE', note: '接受报价后，提交样品申请或创建订单' },
  { stage: 'SAMPLE_FOLLOW_UP', note: '提交样品后持续跟进，移交订单后结束' }
];

export interface WorkTimes {
  morningStart: string;
  morningEnd: string;
  afternoonStart: string;
  afternoonEnd: string;
}

type Periods = [[number, number], [number, number]];

function timeText(value: number) {
  return `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
}

function minutes(value: string) {
  if (!/^\d{2}:\d{2}$/.test(value)) return Number.NaN;
  const [hour, minute] = value.split(':').map(Number);
  return hour * 60 + minute;
}

export function toWorkTimes([morning, afternoon]: InquiryHandlingSettings['work_calendar']['periods']): WorkTimes {
  return {
    morningStart: timeText(morning[0]),
    morningEnd: timeText(morning[1]),
    afternoonStart: timeText(afternoon[0]),
    afternoonEnd: timeText(afternoon[1])
  };
}

export function toPeriods(times: WorkTimes): Periods {
  return [
    [minutes(times.morningStart), minutes(times.morningEnd)],
    [minutes(times.afternoonStart), minutes(times.afternoonEnd)]
  ];
}

const HOUR = 3600000;

/** 按保存前的检查顺序返回第一条问题；没有问题返回空 */
export function checkSettings(settings: InquiryHandlingSettings, periods: Periods): string {
  const invalidPeriod = periods.some(
    ([start, end]) => !Number.isFinite(start) || !Number.isFinite(end) || start >= end
  );
  if (invalidPeriod || periods[0][1] > periods[1][0]) return '请填写完整且不重叠的上午、下午工作时段。';
  const { stage_minutes: stageMinutes } = settings;
  if (handlingStages.some(({ stage }) => !Number.isInteger(stageMinutes[stage]) || stageMinutes[stage] < 1)) {
    return '八个环节的时长均须填写正整数分钟。';
  }
  if (stageMinutes.ASSIGNMENT > stageMinutes.FIRST_RESPONSE) return '分配负责人时限不能超过首次回复时限。';
  // 按北京时间判断是不是星期六
  const anchor = Date.parse(`${settings.work_calendar.rest_saturday}T00:00:00+08:00`);
  if (!Number.isFinite(anchor) || new Date(anchor + 8 * HOUR).getUTCDay() !== 6) {
    return '请选择一个实际休息的星期六作为大小周基准。';
  }
  return '';
}
