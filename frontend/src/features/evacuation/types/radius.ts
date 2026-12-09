/** Resident-visible fields of a point + radius evacuation. */
export interface RadiusEvacuation {
    id: number
    name: string
    center: { lat: number; lng: number }
    radius_m: number
    /** Barangays the circle touched when it was declared (frozen record). */
    barangays: { id: number; name: string }[]
    origin_barangay: { id: number; name: string } | null
    opened_at: string
    my_status: 'inside' | 'safe' | null
    /** Operator-only tallies. */
    inside?: number
    safe?: number
}

export interface RadiusEvacuationHistoryEntry extends Omit<RadiusEvacuation, 'my_status'> {
    closed_at: string
    final_inside: number | null
    final_safe: number | null
}

export interface DeclareRadiusInput {
    lat: number
    lng: number
    radius_m: number
    name?: string
}

export const MIN_RADIUS_M = 50
export const MAX_RADIUS_M = 10_000

/** Server verdict on a circle: who it touches and whether this account may declare it. */
export interface RadiusPreview {
    allowed: boolean
    error: string | null
    /** Share (0–1) of the circle inside neighbouring, non-assigned barangays. */
    neighbor_share: number
    /** Largest neighbour share a restricted account may declare (0–1). */
    limit: number
    barangays: { id: number; name: string; role: 'assigned' | 'neighbor' | 'blocked'; share: number }[]
}
