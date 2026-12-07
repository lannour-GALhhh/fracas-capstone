/** Shapes for the admin System Ops page (GET /api/admin/system/status/). */

/** A dependency probe (database / cache) from the readiness check. */
export interface Probe {
    ok: boolean
    detail: string
}

/** Per-source ingestion freshness (currently just rainfall). */
export interface IngestionSource {
    fresh: boolean
    last_success_at: string | null
    status?: string
    consecutive_failures?: number
}

/** One stage of the ingest -> score -> evacuation pipeline. */
export interface PipelineStage {
    last_run: string | null
    fresh: boolean
}

/** A scheduled job: its cadence, whether an admin paused it, and whether a run is in progress. */
export interface CadenceEntry {
    task: string
    cadence: string
    paused: boolean
    running: boolean
}

export interface SystemStatus {
    healthy: boolean
    database: Probe
    cache: Probe
    ingestion: Record<string, IngestionSource>
    pipeline: {
        rainfall: PipelineStage
        scoring: PipelineStage
        evacuation: PipelineStage
    }
    cadence: CadenceEntry[]
}

/** Auto-detect config (GET/PATCH /api/flood-events/auto-detect-config/). */
export interface AutoDetectConfig {
    enabled: boolean
    threshold_category: 'medium' | 'high' | 'critical'
    updated_at: string
}

/** How a barangay's per-zone hazards collapse to one score. */
export type ZoneAggregation = 'mean' | 'max' | 'area_weighted'

/** Active scoring config (GET /api/admin/risk-configs/active/); only the zone switch is edited here. */
export interface RiskConfigSummary {
    id: number
    name: string
    zone_aggregation: ZoneAggregation
}
