/**
 * 微信小程序页面栈防泄漏路由工具：
 * 避免 navigateTo 入栈后再用 redirectTo 返回导致页面栈触达 10 层上限。
 */
export function reLaunchLogin(switchMode = false): void {
  const url = switchMode ? '/pages/login/index?mode=switch' : '/pages/login/index'
  uni.reLaunch({ url })
}

export function switchToTab(url: string): void {
  if (getCurrentPages().length > 1) {
    uni.reLaunch({ url })
    return
  }
  uni.redirectTo({ url })
}

export function returnToTasksPage(): void {
  const pages = getCurrentPages()
  const prev = pages.length >= 2 ? pages[pages.length - 2] : null
  const prevRoute = (prev?.route ?? '').replace(/^\//, '')
  if (prevRoute === 'pages/tasks/index') {
    uni.navigateBack({ delta: 1 })
    return
  }
  uni.reLaunch({ url: '/pages/tasks/index' })
}
