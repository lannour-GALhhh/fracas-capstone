import { useQuery } from '@tanstack/react-query'

import { syncHazardZones } from '../api/hazardZoneCache'
import { gisKeys } from '../api/queryKeys'

/** Re-check the server version at most this often while the app is open. */
const VERSION_CHECK_MS = 30 * 60 * 1000

/**
 * `file://` URI of the locally cached susceptibility zones, for a MapLibre
 * GeoJSONSource. Only runs once `enabled` (the layer is switched on), so the
 * download never happens for residents who don't open the layer. The URI is not
 * persisted with the query cache: the file itself is the persistent copy.
 */
export const useHazardZones = (enabled: boolean) =>
    useQuery({
        queryKey: gisKeys.hazardZones,
        queryFn: syncHazardZones,
        enabled,
        staleTime: VERSION_CHECK_MS,
        gcTime: Infinity,
        retry: 1,
        meta: { persist: false },
    })
