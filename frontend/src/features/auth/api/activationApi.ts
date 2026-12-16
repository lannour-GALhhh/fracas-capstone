export interface ActivationInfo {
    suggested_username: string
    first_name: string
}

/** Non-2xx reply (`status` + parsed body) or, with `status === 0`, a network failure/timeout. */
export class ActivationRequestError extends Error {
    status: number
    data: Record<string, string[]>

    constructor(status: number, data: Record<string, string[]> = {}) {
        super(status ? `HTTP ${status}` : 'NETWORK')
        this.status = status
        this.data = data
    }
}

const BASE_URL = import.meta.env.VITE_API_URL
const TIMEOUT_MS = 10_000

/**
 * These two calls use plain fetch, not the shared axios client: axios' XHR path
 * stalled forever on some phones (Gmail in-app browser) while fetch worked. The
 * endpoints are anonymous, so the client's auth/refresh interceptors aren't needed.
 */
const post = async <T>(path: string, body: unknown): Promise<T> => {
    const ctl = new AbortController()
    const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS)
    try {
        const res = await fetch(`${BASE_URL}${path}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
            signal: ctl.signal,
        })
        const data = await res.json().catch(() => ({}))
        if (!res.ok) throw new ActivationRequestError(res.status, data)
        return data as T
    } catch (err) {
        if (err instanceof ActivationRequestError) throw err
        throw new ActivationRequestError(0)
    } finally {
        clearTimeout(timer)
    }
}

/** Check an emailed activation link before showing the set-password form. */
export const verifyActivation = (token: string) =>
    post<ActivationInfo>('/api/auth/account-activation/verify/', { token })

/** Set the chosen username + password and activate the account. */
export const completeActivation = (payload: {
    token: string
    username: string
    new_password: string
}) => post('/api/auth/account-activation/', payload)
