import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

import { authApi } from '@/api/auth'
import LoginView from '@/components/auth/LoginView.vue'
import { i18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'

describe('first-run setup on the login page', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    i18n.global.locale.value = 'en'
  })
  afterEach(() => vi.restoreAllMocks())

  it('creates the administrator when no account exists', async () => {
    vi.spyOn(authApi, 'setupStatus').mockResolvedValue({ needed: true })
    const setup = vi.spyOn(useAuthStore(), 'setup').mockResolvedValue()
    const wrapper = mount(LoginView, { global: { plugins: [i18n] } })
    await flushPromises()

    expect(wrapper.text()).toContain('First start')
    await wrapper.get('input[name="username"]').setValue('lawyer')
    await wrapper.get('input[name="password"]').setValue('short')
    await wrapper.get('input[name="password-confirm"]').setValue('short')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('at least 10')
    expect(setup).not.toHaveBeenCalled()

    await wrapper.get('input[name="password"]').setValue('a long password')
    await wrapper.get('input[name="password-confirm"]').setValue('a long passwrd')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[role="alert"]').text()).toContain('do not match')

    await wrapper.get('input[name="password-confirm"]').setValue('a long password')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(setup).toHaveBeenCalledWith({ username: 'lawyer', password: 'a long password' })
  })

  it('shows the normal sign-in when setup is done', async () => {
    vi.spyOn(authApi, 'setupStatus').mockResolvedValue({ needed: false })
    const wrapper = mount(LoginView, { global: { plugins: [i18n] } })
    await flushPromises()
    expect(wrapper.find('input[name="password-confirm"]').exists()).toBe(false)
    expect(wrapper.get('button[type="submit"]').text()).toBe('Sign in')
  })
})
