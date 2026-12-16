import { useQuery } from '@tanstack/react-query'

import apiClient from '@/core/apiClient'

/** A live "flood here" circle an operator marked on the map (GET /api/flood-updates/). */
export interface FloodUpdate {
    id: number
    name: string
    center: { lat: number; lng: number }
    radius_m: number
    barangays: { id: number; name: string }[]
    expires_at: string
}

/** Violet, to read as distinct from the red evacuation circles. */
export const FLOOD_COLOR = '#8b5cf6'

// Same cadence as the evacuation feeds: appears/clears within a cycle.
const REFRESH_MS = 30_000

/** Areas currently reported flooded — shown to every resident. */
export const useFloodUpdates = () =>
    useQuery({
        queryKey: ['flood-updates'],
        queryFn: async () => (await apiClient.get<FloodUpdate[]>('/api/flood-updates/')).data,
        staleTime: 0,
        refetchInterval: REFRESH_MS,
    })
