import { useCallback } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getHazardZones, getHazardZonesDetailed } from '../api/gisApi'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import type { HazardZoneCollection } from '../types/api'
import { gisKeys } from './queryKeys'

/** Accounts limited to some barangays only get the zones inside them. */
const useScopedSelect = () => {
    const { scope } = useBarangayScope()
    return useCallback(
        (data: HazardZoneCollection): HazardZoneCollection =>
            scope
                ? { ...data, features: data.features.filter((f) => scope.has(f.properties.barangay)) }
                : data,
        [scope],
    )
}

/** Hazard-zone geometries, cached for the session like barangay boundaries. */
export const useHazardZones = () => {
    const select = useScopedSelect()
    return useQuery({
        select,
        queryKey: gisKeys.hazardZones,
        queryFn: getHazardZones,
        staleTime: Infinity,
        gcTime: Infinity,
    })
}

/** Full-precision geometries for one viewport bbox; only fetched once `bbox` is set. */
export const useHazardZonesDetailed = (bbox: string | null) => {
    const select = useScopedSelect()
    return useQuery({
        select,
        queryKey: gisKeys.hazardZonesDetailed(bbox ?? ''),
        queryFn: () => getHazardZonesDetailed(bbox as string),
        enabled: bbox !== null,
        placeholderData: keepPreviousData, // keep the old viewport's zones on screen while panning
        staleTime: Infinity,
        gcTime: 10 * 60 * 1000,
    })
}
