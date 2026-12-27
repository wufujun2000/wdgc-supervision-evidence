import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useWxLogin } from '@/composables/useWxLogin'
import { useUserStore } from '@/store/userStore'

const mocks = vi.hoisted(() => ({
  login: vi.fn(),
  mpPasswordLogin: vi.fn(),
  wxBind: vi.fn(),
  wxPhoneLogin: vi.fn(),
  getCurrentUserInfo: vi.fn(),
}))

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))

vi.mock('@/api/module_system/auth', () => ({
  default: {
    login: mocks.login,
    mpPasswordLogin: mocks.mpPasswordLogin,
    wxBind: mocks.wxBind,
    wxPhoneLogin: mocks.wxPhoneLogin,
  },
}))

vi.mock('@/api/module_system/user', () => ({
  default: {
    getCurrentUserInfo: mocks.getCurrentUserInfo,
  },
}))

vi.mock('@/utils/storage', () => ({
  Storage: {
    get: vi.fn(),
    set: vi.fn(),
    remove: vi.fn(),
  },
}))

function loginResult() {
  return {
    access_token: 'access-token',
    refresh_token: 'refresh-token',
    token_type: 'bearer',
    expires_in: 3600,
  }
}

beforeEach(() => {
  setActivePinia(createPinia())
  mocks.login.mockResolvedValue(loginResult())
  mocks.mpPasswordLogin.mockResolvedValue(loginResult())
  mocks.wxPhoneLogin.mockResolvedValue(loginResult())
  mocks.getCurrentUserInfo.mockResolvedValue({ id: 1, username: 'member' })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('小程序与通用账密登录分流', () => {
  it('通用账密登录仍调用 /login 对应方法，不走小程序专用接口', async () => {
    const store = useUserStore()

    await store.login({ username: 'member', password: 'secret' })

    expect(mocks.login).toHaveBeenCalledWith({ username: 'member', password: 'secret' })
    expect(mocks.mpPasswordLogin).not.toHaveBeenCalled()
  })

  it('小程序专用账密登录每次取得新 code，且不调用 wxBind 或通用 /login', async () => {
    const uniLogin = vi.fn()
      .mockResolvedValueOnce({ code: 'code-1' })
      .mockResolvedValueOnce({ code: 'code-2' })
    vi.stubGlobal('uni', { login: uniLogin, showToast: vi.fn() })
    const store = useUserStore()
    const { wxPasswordLogin } = useWxLogin()

    await wxPasswordLogin('member', 'secret')
    await wxPasswordLogin('member', 'secret')

    expect(mocks.mpPasswordLogin.mock.calls).toEqual([
      [{ code: 'code-1', username: 'member', password: 'secret' }],
      [{ code: 'code-2', username: 'member', password: 'secret' }],
    ])
    expect(store.userInfo).toMatchObject({ id: 1, username: 'member' })
    expect(mocks.wxBind).not.toHaveBeenCalled()
    expect(mocks.login).not.toHaveBeenCalled()
  })

  it('wxPhoneLogin 强制同时传入 phone code 与 uni.login login_code', async () => {
    const uniLogin = vi.fn().mockResolvedValueOnce({ code: 'login-code-xyz' })
    vi.stubGlobal('uni', { login: uniLogin, showToast: vi.fn() })
    const { wxPhoneLogin } = useWxLogin()

    await wxPhoneLogin('phone-code-123')

    expect(mocks.wxPhoneLogin).toHaveBeenCalledWith({
      code: 'phone-code-123',
      login_code: 'login-code-xyz',
    })
  })
})
