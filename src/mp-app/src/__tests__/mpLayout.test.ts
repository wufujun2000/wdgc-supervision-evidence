import { afterEach, describe, expect, it, vi } from 'vitest'
import { computeMpNavMetrics, resetMpNavMetricsCache } from '@/utils/mpLayout'

afterEach(() => {
  resetMpNavMetricsCache()
  vi.unstubAllGlobals()
})

describe('mpLayout — getWindowInfo 优先与旧基础库懒降级', () => {
  it('新基础库存在 uni.getWindowInfo 时直接消费，绝不调用旧版 getSystemInfoSync', () => {
    const getWindowInfo = vi.fn(() => ({ statusBarHeight: 44, windowWidth: 390 }))
    const getSystemInfoSync = vi.fn(() => ({ statusBarHeight: 20, windowWidth: 375 }))
    const getMenuButtonBoundingClientRect = vi.fn(() => ({ top: 50, height: 32, left: 290, bottom: 82 }))
    vi.stubGlobal('uni', { getWindowInfo, getSystemInfoSync, getMenuButtonBoundingClientRect })

    const metrics = computeMpNavMetrics(true)

    expect(getWindowInfo).toHaveBeenCalledOnce()
    expect(getSystemInfoSync).not.toHaveBeenCalled()
    expect(metrics.statusBarHeight).toBe(44)
    expect(metrics.capsuleRightInset).toBeGreaterThanOrEqual(108)
  })

  it('旧基础库缺失 uni.getWindowInfo 时懒降级调用 uni.getSystemInfoSync', () => {
    const getSystemInfoSync = vi.fn(() => ({ statusBarHeight: 24, windowWidth: 375 }))
    vi.stubGlobal('uni', { getSystemInfoSync })

    const metrics = computeMpNavMetrics(true)

    expect(getSystemInfoSync).toHaveBeenCalledOnce()
    expect(metrics.statusBarHeight).toBe(24)
    expect(metrics.navBarHeight).toBe(44)
  })
})
