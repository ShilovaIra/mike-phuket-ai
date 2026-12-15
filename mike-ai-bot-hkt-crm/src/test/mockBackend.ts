const deal = {
  id: 'deal-1',
  company_name: 'Credo Tour',
  contact_name: 'Nina',
  stage: 'Новый лид',
  owner_email: 'manager@example.com',
  payment_status: 'unpaid',
  currency: 'THB',
  regular_price: null,
  discount: null,
  final_price: null,
  start_date: null,
  end_date: null,
  loss_reason: null,
}

export function resetMockBackend() {}

export function installFetchMock() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.url
      const method = init?.method ?? 'GET'
      if (url.endsWith('/api/crm/login') && method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}')) as { email: string; password: string }
        if (body.email === 'manager@example.com' && body.password === 'secret') {
          return json({ access_token: 'crm-token', token_type: 'bearer' })
        }
        return json({ detail: 'Неверный email или пароль' }, 401)
      }
      if (url.endsWith('/api/crm/deals') && method === 'GET') {
        return json([deal])
      }
      if (url.endsWith('/api/crm/me') && method === 'GET') {
        return json({ email: 'manager@example.com', role: 'manager' })
      }
      return json({ detail: 'not found' }, 404)
    }),
  )
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}
