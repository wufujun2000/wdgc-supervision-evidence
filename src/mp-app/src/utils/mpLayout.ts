export interface MpNavMetrics {
  statusBarHeight: number
  navBarHeight: number
  capsuleRightInset: number
  isMpWeixin: boolean
}

let cachedMetrics: MpNavMetrics | null = null

/** 仅用于单元测试或窗口尺寸变更后重置缓存 */
export function resetMpNavMetricsCache(): void {
  cachedMetrics = null
}

/**
 * 内部实现：优先判断并调用 uni.getWindowInfo，不可用（或字段缺失）时才懒降级调用 uni.getSystemInfoSync。
 * 避免微信基础库 3.5+ 触发旧版 getSystemInfoSync 弃用告警。
 */
export function computeMpNavMetrics(isWeixinRuntime: boolean): MpNavMetrics {
  if (!isWeixinRuntime) {
    return {
      statusBarHeight: 0,
      navBarHeight: 44,
      capsuleRightInset: 88,
      isMpWeixin: false,
    }
  }

  try {
    const uniAny = uni as unknown as {
      getWindowInfo?: () => { statusBarHeight?: number, windowWidth?: number }
      getSystemInfoSync?: () => { statusBarHeight?: number, windowWidth?: number }
      getMenuButtonBoundingClientRect?: () => {
        top: number
        height: number
        left: number
        bottom: number
      }
    }

    const winInfo = typeof uniAny.getWindowInfo === 'function'
      ? uniAny.getWindowInfo()
      : undefined

    let statusBarHeight: number | undefined = typeof winInfo?.statusBarHeight === 'number'
      ? winInfo.statusBarHeight
      : undefined
    let windowWidth: number | undefined = typeof winInfo?.windowWidth === 'number'
      ? winInfo.windowWidth
      : undefined

    // 仅当 getWindowInfo 不可用或未返回所需字段时，才懒降级调用旧版 getSystemInfoSync
    if ((statusBarHeight === undefined || windowWidth === undefined) && typeof uniAny.getSystemInfoSync === 'function') {
      const sysInfo = uniAny.getSystemInfoSync()
      if (statusBarHeight === undefined)
        statusBarHeight = sysInfo?.statusBarHeight
      if (windowWidth === undefined)
        windowWidth = sysInfo?.windowWidth
    }

    const safeStatusBarHeight = Number(statusBarHeight ?? 20)
    const safeWindowWidth = Number(windowWidth ?? 375)

    let navBarHeight = 44
    let capsuleRightInset = 96

    if (typeof uniAny.getMenuButtonBoundingClientRect === 'function') {
      try {
        const menu = uniAny.getMenuButtonBoundingClientRect()
        if (menu && menu.height > 0 && menu.top >= safeStatusBarHeight) {
          const gap = Math.max(4, menu.top - safeStatusBarHeight)
          navBarHeight = Math.max(44, Math.round(gap * 2 + menu.height))
          capsuleRightInset = Math.max(94, Math.ceil(safeWindowWidth - menu.left + 8))
        }
      }
      catch {
        // 个别基础库或模拟器暂未返回胶囊几何信息，保留安全兜底值
      }
    }

    return {
      statusBarHeight: safeStatusBarHeight,
      navBarHeight,
      capsuleRightInset,
      isMpWeixin: true,
    }
  }
  catch {
    return {
      statusBarHeight: 20,
      navBarHeight: 44,
      capsuleRightInset: 96,
      isMpWeixin: true,
    }
  }
}

/**
 * 读取微信小程序状态栏高度与右上角原生胶囊安全避让区；H5 端保持既有默认尺寸。
 */
export function getMpNavMetrics(): MpNavMetrics {
  if (cachedMetrics)
    return cachedMetrics

  let isWeixin = false
  // #ifdef MP-WEIXIN
  isWeixin = true
  // #endif

  cachedMetrics = computeMpNavMetrics(isWeixin)
  return cachedMetrics
}
