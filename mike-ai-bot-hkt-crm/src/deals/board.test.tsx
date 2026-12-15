import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import App from '../App'

test('manager logs in, sees the board, and opens the deal', async () => {
  const user = userEvent.setup()
  render(
    <MemoryRouter initialEntries={['/login']}>
      <App />
    </MemoryRouter>,
  )

  await user.type(screen.getByLabelText(/email/i), 'manager@example.com')
  await user.type(screen.getByLabelText(/пароль/i), 'secret')
  await user.click(screen.getByRole('button', { name: /войти/i }))

  expect(await screen.findByRole('heading', { name: 'Сделки' })).toBeInTheDocument()
  await user.click(await screen.findByRole('link', { name: 'Credo Tour' }))

  expect(await screen.findByRole('heading', { name: 'Credo Tour' })).toBeInTheDocument()
  expect(screen.getByText('Nina')).toBeInTheDocument()
})
