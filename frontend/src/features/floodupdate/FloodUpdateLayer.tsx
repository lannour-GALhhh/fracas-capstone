import { useEffect, useMemo } from 'react'
import type { GeoJSONSource } from 'maplibre-gl'
import { useMap } from '@/common/ui/map'
import { circlePolygon } from '@/features/evacuation/utils/circle'
import { useFloodUpdates } from './hooks'
import { FLOOD_COLOR } from './types'

const SOURCE = 'flood-updates'
const FILL = 'flood-updates-fill'
const LINE = 'flood-updates-line'

export interface FloodDraft {
    lng: number
    lat: number
    radiusM: number
}

interface Props {
    visible: boolean
    /** Circle being placed, previewed with a dashed outline. */
    draft?: FloodDraft | null
}

/** Active flood updates (solid violet) and the circle being placed (dashed). */
const FloodUpdateLayer = ({ visible, draft = null }: Props) => {
    const { map, isLoaded } = useMap()
    const { data } = useFloodUpdates()

    const collection = useMemo(
        () => ({
            type: 'FeatureCollection' as const,
            features: [
                ...(data ?? []).map((u) => ({
                    type: 'Feature' as const,
                    properties: { draft: false },
                    geometry: circlePolygon(u.center.lng, u.center.lat, u.radius_m),
                })),
                ...(draft
                    ? [
                          {
                              type: 'Feature' as const,
                              properties: { draft: true },
                              geometry: circlePolygon(draft.lng, draft.lat, draft.radiusM),
                          },
                      ]
                    : []),
            ],
        }),
        [data, draft],
    )

    useEffect(() => {
        if (!map || !isLoaded) return
        const beforeId = map.getStyle().layers?.find((l) => l.type === 'symbol')?.id
        map.addSource(SOURCE, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
        map.addLayer(
            {
                id: FILL,
                type: 'fill',
                source: SOURCE,
                paint: { 'fill-color': FLOOD_COLOR, 'fill-opacity': ['case', ['get', 'draft'], 0.14, 0.32] },
            },
            beforeId,
        )
        map.addLayer(
            {
                id: LINE,
                type: 'line',
                source: SOURCE,
                paint: { 'line-color': FLOOD_COLOR, 'line-width': 2 },
                filter: ['!', ['get', 'draft']],
            },
            beforeId,
        )
        map.addLayer(
            {
                id: `${LINE}-draft`,
                type: 'line',
                source: SOURCE,
                paint: { 'line-color': FLOOD_COLOR, 'line-width': 2, 'line-dasharray': [2, 2] },
                filter: ['get', 'draft'],
            },
            beforeId,
        )
        return () => {
            if (!map.getStyle()) return
            for (const id of [`${LINE}-draft`, LINE, FILL]) if (map.getLayer(id)) map.removeLayer(id)
            if (map.getSource(SOURCE)) map.removeSource(SOURCE)
        }
    }, [map, isLoaded])

    useEffect(() => {
        if (!map || !isLoaded) return
        ;(map.getSource(SOURCE) as GeoJSONSource | undefined)?.setData(collection as never)
    }, [map, isLoaded, collection])

    useEffect(() => {
        if (!map || !isLoaded) return
        for (const id of [FILL, LINE, `${LINE}-draft`])
            if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible || draft ? 'visible' : 'none')
    }, [map, isLoaded, visible, draft])

    return null
}

export default FloodUpdateLayer
