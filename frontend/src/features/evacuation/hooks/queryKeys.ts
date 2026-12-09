import type { EvacuationHistoryFilters } from '../types/api'

/** Centralized query keys for the evacuation feature. */
export const evacuationKeys = {
    /** The shared active-evacuations aggregate (map badges + page cards read it). */
    active: (mine = false) => (mine ? (['evacuation', 'active', 'mine'] as const) : (['evacuation', 'active'] as const)),
    /** Root for the archive, so marking one safe invalidates every filtered page. */
    history: () => ['evacuation', 'history'] as const,
    historyList: (filters: EvacuationHistoryFilters) =>
        [...evacuationKeys.history(), filters] as const,
}
