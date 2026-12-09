import type { Address } from '@/features/user/types'
import type { Role } from '@/common/types/Role'

/** Console-managed roles; residents are excluded server-side. */
export type UserStatus = 'active' | 'pending' | 'inactive'

export type ConsoleRole = Exclude<Role, 'resident'>

/** One row of GET /api/admin/users/ (mirrors AdminUserSerializer). */
export interface AdminUser {
    id: number
    username: string
    email: string
    first_name: string
    last_name: string
    phone_number: string | null
    phone_verified: boolean
    is_active: boolean
    status: UserStatus
    is_operator: boolean
    is_staff: boolean
    /** Barangays the account may act in; empty = all. */
    barangays: number[]
    role: Role
    date_joined: string
    last_login: string | null
}

/** Server-side filters for the admin user list. `page` drives DRF pagination. */
export interface AdminUserFilters {
    search?: string
    role?: ConsoleRole
    is_active?: boolean
    status?: UserStatus
    barangay?: number
    page?: number
}

/** POST /api/admin/users/ payload — provisions a new console account. */
export interface CreateUserPayload {
    email: string
    first_name: string
    last_name: string
    phone_number?: string
    address?: Address
    is_operator?: boolean
    is_staff?: boolean
    barangays?: number[]
}

/** PATCH /api/admin/users/:id/ payload — profile edits and/or role/status flags. */
export type UpdateUserPayload = Partial<
    Pick<
        AdminUser,
        'email' | 'first_name' | 'last_name' | 'phone_number' | 'is_active' | 'is_operator' | 'is_staff' | 'barangays'
    >
>

/** POST /api/admin/users/:id/reset-password/ response — shown once. */
export interface ResetPasswordResult {
    password: string
}
