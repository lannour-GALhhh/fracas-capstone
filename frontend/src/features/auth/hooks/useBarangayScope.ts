import { useMemo } from 'react'
import { useAuth } from '@/features/auth/context/useAuth'
import { useCurrentUser } from '@/features/user/hooks/useCurrentUser'

export interface BarangayScope {
    /** Assigned barangay ids, or null when the account is unrestricted. */
    scope: Set<number> | null
    /** True while the profile that carries the assignment is still loading. */
    loading: boolean
    /** Whether the account may act on (and see) this barangay. */
    canAct: (barangayId: number | null | undefined) => boolean
}

/** Which barangays the signed-in console account is limited to (admins: none). */
export const useBarangayScope = (): BarangayScope => {
    const { isAdmin } = useAuth()
    const { data, isLoading } = useCurrentUser()
    const ids = data?.barangays
    return useMemo(() => {
        const scope = !isAdmin && ids && ids.length > 0 ? new Set(ids) : null
        return {
            scope,
            loading: isLoading,
            canAct: (id) => scope === null || (id != null && scope.has(id)),
        }
    }, [isAdmin, ids, isLoading])
}
