import { describe, expect, it } from 'vitest'

import { splitSource } from './assistantSource'

describe('splitSource', () => {
  it('splits urls and text', () => {
    expect(splitSource('https://www.reimo.com/a ；https://lei.test/x ；知识库《产品》')).toEqual([
      { text: 'reimo.com', url: 'https://www.reimo.com/a' },
      { text: 'lei.test', url: 'https://lei.test/x' },
      { text: '知识库《产品》' },
    ])
    expect(splitSource('推断依据：https://a.test/p')).toEqual([{ text: '推断依据：' }, { text: 'a.test', url: 'https://a.test/p' }])
    expect(splitSource('javascript:alert(1)')).toEqual([{ text: 'javascript:alert(1)' }])
  })
})
