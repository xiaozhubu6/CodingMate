import { describe, expect, it } from 'vitest'
import { needsModelSetup } from './modelSetup'

describe('未配置模型时引导', () => {
  it('没有 key 时需要先配置模型', () => {
    expect(needsModelSetup({ key_configured: false })).toBe(true)
  })

  it('已经配好 key 或模型信息尚未加载时不打断', () => {
    expect(needsModelSetup({ key_configured: true })).toBe(false)
    expect(needsModelSetup(null)).toBe(false)
    expect(needsModelSetup(undefined)).toBe(false)
  })
})
