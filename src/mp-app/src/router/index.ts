/// <reference types="@uni-helper/vite-plugin-uni-pages/client" />
import { createRouter } from '@wot-ui/router'
import { pages, subPackages } from 'virtual:uni-pages'
import { useMpSessionStore } from '@/store/mpSessionStore'
import { useUserStore } from '@/store/userStore'

function generateRoutes() {
  const routes = pages.map(page => ({ ...page, path: `/${page.path}` }))
  if (subPackages && subPackages.length > 0) {
    subPackages.forEach((subPackage) => {
      const subRoutes = subPackage.pages.map((page: (typeof pages)[number]) => ({
        ...page,
        path: `/${subPackage.root}/${page.path}`,
      }))
      routes.push(...subRoutes)
    })
  }
  return routes
}

const router = createRouter({
  routes: generateRoutes(),
})

router.beforeEach((to, _from, next) => {
  const userStore = useUserStore()
  const sessionStore = useMpSessionStore()
  const isLoginPage = to.name === 'login' || to.path === '/pages/login/index'

  if (!isLoginPage && !userStore.isLoggedIn()) {
    next({
      path: '/pages/login/index',
      navType: 'replace',
    })
    return
  }

  // 允许已登录用户通过 ?mode=switch 或未选项目时停留在登录页切换项目
  const isSwitchMode = (to.query as Record<string, string> | undefined)?.mode === 'switch'
  if (isLoginPage && userStore.isLoggedIn() && !isSwitchMode && sessionStore.selectedProjectId > 0 && !userStore.userInfo?.pwd_must_change) {
    next({ path: '/pages/home/index', navType: 'replace' })
    return
  }

  next()
})

export default router
