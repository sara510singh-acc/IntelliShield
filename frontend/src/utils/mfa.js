export const mfaApi = 'http://127.0.0.1:8000/auth/mfa'

export async function fetchMfaStatus(token, signal) {
  const response = await fetch(`${mfaApi}/status`, {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  })
  if (response.status === 401) return null
  if (!response.ok) throw new Error('Unable to load authenticator status.')

  const { status } = await response.json()
  if (!['not_enrolled', 'pending', 'confirmed'].includes(status)) {
    throw new Error('Unexpected authenticator status.')
  }
  return status
}

export function otpInput(value) {
  return value.replace(/[^0-9]/g, '').slice(0, 6)
}

export function challengeError(status, code) {
  if (code === 'mfa_challenge_expired' || code === 'mfa_challenge_used' ||
      code === 'mfa_challenge_invalid') {
    return { message: 'This challenge has ended. Start sign-in again.', retry: false }
  }
  if (status === 429) {
    return { message: 'Too many attempts. Wait before starting sign-in again.', retry: false }
  }
  if (code === 'mfa_otp_replayed') {
    return { message: 'That code was already used. Wait for a new authenticator code.', retry: true }
  }
  if (code === 'mfa_otp_invalid') {
    return { message: 'That code is incorrect. Try again.', retry: true }
  }
  return { message: 'Unable to verify the code. Try again.', retry: true }
}
