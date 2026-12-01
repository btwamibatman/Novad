import { createPinia, setActivePinia } from 'pinia'

import { authApi } from '@/api/auth'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import type { AuthSession } from '@/types/auth'

const activeSession: AuthSession = {
  session_id: 'active-session',
  expires_at: '2099-01-01T00:00:00Z',
  user: { id: 1, username: 'test-user' },
}

describe('auth store session checks', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('keeps an established session after a transient server error', async () => {
    const store = useAuthStore()
    store.session = activeSession
    store.status = 'authenticated'
    vi.spyOn(authApi, 'me').mockRejectedValue(
      new ApiError('Service temporarily unavailable', 503, null, null),
    )

    await expect(store.checkSession()).rejects.toMatchObject({ status: 503 })

    expect(store.session).toEqual(activeSession)
    expect(store.status).toBe('authenticated')
  })

  it('clears an established session when the server rejects it', async () => {
    const store = useAuthStore()
    store.session = activeSession
    store.status = 'authenticated'
    vi.spyOn(authApi, 'me').mockRejectedValue(
      new ApiError('Authentication required', 401, null, null),
    )

    await expect(store.checkSession()).resolves.toBeNull()

    expect(store.session).toBeNull()
    expect(store.status).toBe('anonymous')
  })
})
