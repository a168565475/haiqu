import { reactive, ref } from 'vue';
import { describe, expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { placementSteps } from './placement-steps';
import type { PlacementState } from './use-placement';

const place = (extra = {}) => ({ warehouseId: '', zoneId: '', locationId: '', perBox: '', ...extra });
const full = place({ warehouseId: 'w', zoneId: 'z', locationId: 'l' });
const row = (id: string, color: string) => ({ id, actual_color: color, received_quantity: 30, unit_name: '张' });

function state(shared = place(), batch: Array<{ color: string; place: ReturnType<typeof place> }> = []) {
  const batchRows = batch.map(({ color, place: value }) => ({ id: color, item: row(color, color), place: value }));
  const places = batch.length ? batch.map(item => item.place) : [shared];
  return {
    placementTarget: ref({ ...row('r', '大红'), batch_items: batchRows.map(({ item }) => item) }),
    placementOptions: ref({}),
    placementError: ref(''),
    placement: reactive(shared),
    batchRows: ref(batchRows),
    placementReady: ref(places.every(item => item.locationId))
  } as unknown as PlacementState;
}
const say = (value: PlacementState, ...settled: string[]) =>
  currentStep(placementSteps(value, guideContext(...settled)));

describe('教我确认成品入库', () => {
  it('先点数，再选仓、库区、库位，每箱数量可以不填', () => {
    expect(say(state())).toMatchObject({ text: '把货点一遍，跟单子对一对。', list: ['大红：30 张'] });
    expect(say(state(), 'count').text).toBe('放进哪个仓？');
    expect(say(state(place({ warehouseId: 'w' })), 'count').text).toBe('放在哪个库区？');
    expect(say(state(place({ warehouseId: 'w', zoneId: 'z' })), 'count').text).toBe('放在哪个库位？');
    expect(say(state(full), 'count').text).toContain('一箱装多少？');
    expect(say(state({ ...full, perBox: '2.5' }), 'count').text).toContain('只能填整数');
    expect(say(state(full), 'count', 'per-box').text).toBe('货放好了，就点「确认入库」。');
  });

  it('几种颜色统一选过后，单独改过又没选完的那一种要补上', () => {
    const value = state(full, [
      { color: '藏青', place: { ...full } },
      { color: '墨绿', place: place({ warehouseId: 'w2' }) }
    ]);
    expect(say(value, 'count').text).toBe('「墨绿」放在哪个库区？');
  });

  it('库位读不出来时说明原因', () => {
    const value = state();
    value.placementOptions.value = undefined;
    value.placementError.value = '成品库位读取失败。';
    expect(say(value)).toMatchObject({ text: '库位没有读出来。', tip: '成品库位读取失败。' });
  });
});
