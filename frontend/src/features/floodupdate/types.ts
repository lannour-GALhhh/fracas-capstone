/** A live "flood here" circle (GET /api/flood-updates/). */
export interface FloodUpdate {
    id: number
    name: string
    center: { lat: number; lng: number }
    radius_m: number
    barangays: { id: number; name: string }[]
    origin_barangay: { id: number; name: string } | null
    /** The auto-created pending flood event. */
    flood_event: number
    created_by_name: string | null
    created_at: string
    /** Auto-resolve time: 24 hours after it was created. */
    expires_at: string
    resolved_at: string | null
}

export interface CreateFloodUpdateInput {
    lat: number
    lng: number
    radius_m: number
    name?: string
    /** Verifies this resident report as part of marking the flood. */
    report?: number
}

export const MIN_FLOOD_RADIUS_M = 50
export const MAX_FLOOD_RADIUS_M = 10_000
export const FLOOD_COLOR = '#8b5cf6'
