import { useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import { getBarangays } from '../api/gisApi'
import type { BarangayFeatureCollection } from '../types/api'
import { gisKeys } from './queryKeys'

/**
 * Barangay geometries. Effectively static, so cache them for the session.
 * Accounts limited to some barangays only ever receive their own.
 */
export const useBarangays = () => {
    const { scope } = useBarangayScope()
    const select = useCallback(
        (data: BarangayFeatureCollection): BarangayFeatureCollection =>
            scope
                ? { ...data, features: data.features.filter((f) => scope.has(f.properties.id)) }
                : data,
        [scope],
    )
    return useQuery({
        queryKey: gisKeys.barangays,
        queryFn: getBarangays,
        staleTime: Infinity,
        gcTime: Infinity,
        select,
    })
}
