import { useCallback, useMemo, useRef, useState } from 'react'
import { affectedBarangays } from '@/features/evacuation/utils/affected'
import { MapPin } from 'lucide-react'
import { Map, MapControls, MapMarker, MarkerContent, type MapRef } from '@/common/ui/map'
import { useAuth } from '@/features/auth/context/useAuth'
import { toast } from 'sonner'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import MassEvacuationDialog from '@/features/evacuation/component/MassEvacuationDialog'
import MassEvacuationControls from './MassEvacuationControls'
import RadiusEvacuationButton from './RadiusEvacuationButton'
import MapPlacementClick from './MapPlacementClick'
import FloodUpdateButton from '@/features/floodupdate/FloodUpdateButton'
import FloodUpdateLayer from '@/features/floodupdate/FloodUpdateLayer'
import FloodUpdatePanel from '@/features/floodupdate/FloodUpdatePanel'
import FloodUpdatesCard from '@/features/floodupdate/FloodUpdatesCard'
import RadiusEvacuationPanel from '@/features/evacuation/component/RadiusEvacuationPanel'
import RadiusEvacuationLayer from '@/features/evacuation/map/RadiusEvacuationLayer'
import type { RiskFeatureCollection, SusceptibilityLevel } from '../types/api'
import { collectionBounds, featureBoundsById, fitBox } from '../utils/bounds'
import BarangayChoropleth from './BarangayChoropleth'
import BarangayTooltip from './BarangayTooltip'
import HazardZoneLayer from './HazardZoneLayer'
import EvacuationLayer from '../poi/EvacuationLayer'
import OwnBarangayPin from './OwnBarangayPin'
import FocusCenter from '../poi/FocusCenter'
import EvacuationPingLayer from '@/features/evacuation/map/EvacuationPingLayer'
import EvacuationPulseLayer from '@/features/evacuation/map/EvacuationPulseLayer'
import RainfallLayer from './RainfallLayer'
import BarangaySearch from './BarangaySearch'
import { type LayerVisibility } from '../constants/layers'
import { type ZoneColorMode } from '../constants/susceptibility'

interface GISMapProps {
    data: RiskFeatureCollection | null
    selectedId: number | null
    onSelect: (id: number | null) => void
    panelWidth: number
    layers: LayerVisibility
    zoneColorMode: ZoneColorMode
    /** Susceptibility levels currently switched on — filters the hazard zones. */
    visibleLevels: SusceptibilityLevel[]
    /** Evacuation center to fly to on load (from the Evacuation Centers page). */
    focusCenterId?: number | null
    /** Admin rainfall simulation: data is hypothetical, so real evacuation actions are hidden. */
    simulating?: boolean
}

/** Centre of a barangay's bounding box, to anchor its hover tooltip. */
const centroidOf = (
    data: RiskFeatureCollection,
    id: number,
): [number, number] | null => {
    const box = featureBoundsById(data, id)
    return box ? [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] : null
}

const GISMap = ({
    data,
    selectedId,
    onSelect,
    panelWidth,
    layers,
    zoneColorMode,
    visibleLevels,
    focusCenterId = null,
    simulating = false,
}: GISMapProps) => {
    const [hoveredId, setHoveredId] = useState<number | null>(null)
    const mapRef = useRef<MapRef>(null)
    const { isOperator: isOperatorRole } = useAuth()
    const { canAct } = useBarangayScope()
    const isOperator = isOperatorRole && !simulating
    const [massActive, setMassActive] = useState(false)
    const [massIds, setMassIds] = useState<number[]>([])
    const [confirmOpen, setConfirmOpen] = useState(false)
    const [radiusActive, setRadiusActive] = useState(false)
    const [radiusPoint, setRadiusPoint] = useState<{ lng: number; lat: number } | null>(null)
    const [radiusM, setRadiusM] = useState(500)

    const [floodActive, setFloodActive] = useState(false)
    const [floodPoint, setFloodPoint] = useState<{ lng: number; lat: number } | null>(null)
    const [floodM, setFloodM] = useState(300)

    const endFlood = () => {
        setFloodActive(false)
        setFloodPoint(null)
    }

    const endRadius = () => {
        setRadiusActive(false)
        setRadiusPoint(null)
    }

    const toggleMass = useCallback(
        (id: number | null) => {
            if (id == null) return
            if (!canAct(id)) {
                toast.error('Outside your assigned barangays', {
                    description: 'You can only evacuate barangays assigned to your account.',
                })
                return
            }
            setMassIds((ids) => (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]))
        },
        [canAct],
    )

    const endMass = () => {
        setMassActive(false)
        setMassIds([])
        setConfirmOpen(false)
    }

    const radiusBarangays = useMemo(
        () =>
            radiusPoint ? affectedBarangays(data, radiusPoint.lng, radiusPoint.lat, radiusM) : [],
        [data, radiusPoint, radiusM],
    )

    const floodBarangays = useMemo(
        () => (floodPoint ? affectedBarangays(data, floodPoint.lng, floodPoint.lat, floodM) : []),
        [data, floodPoint, floodM],
    )

    const massTargets = (data?.features ?? [])
        .filter((f) => massIds.includes(f.properties.id))
        .map((f) => ({
            id: f.properties.id,
            name: f.properties.name,
            score: f.properties.score,
            category: f.properties.category,
        }))

    const handleResetView = useCallback(() => {
        const map = mapRef.current
        if (!map || !data) return
        const box = collectionBounds(data)
        if (box) fitBox(map, box, panelWidth, 800)
    }, [data, panelWidth])

    const hoverCentroid = data && hoveredId != null ? centroidOf(data, hoveredId) : null

    return (
        <div className='relative h-full w-full overflow-hidden'>
            {/* Barangay search, centered above the map. */}
            <div className='absolute top-20 left-1/2 z-10 flex -translate-x-1/2 items-center gap-2'>
                <BarangaySearch data={data} onSelect={onSelect} />
                {isOperator && selectedId == null && !radiusActive && !floodActive && (
                    <MassEvacuationControls
                        active={massActive}
                        selectedCount={massIds.length}
                        onStart={() => {
                            onSelect(null)
                            setMassActive(true)
                        }}
                        onProceed={() => setConfirmOpen(true)}
                        onCancel={endMass}
                    />
                )}
                {isOperator && selectedId == null && !massActive && !radiusActive && !floodActive && (
                    <RadiusEvacuationButton
                        onClick={() => {
                            onSelect(null)
                            setRadiusActive(true)
                        }}
                    />
                )}
                {isOperator && selectedId == null && !massActive && !radiusActive && !floodActive && (
                    <FloodUpdateButton
                        onClick={() => {
                            onSelect(null)
                            setFloodActive(true)
                        }}
                    />
                )}
            </div>
            {radiusActive && (
                <div className='absolute top-32 left-1/2 z-10 -translate-x-1/2'>
                    <RadiusEvacuationPanel
                        point={radiusPoint}
                        radiusM={radiusM}
                        barangays={radiusBarangays}
                        onRadiusChange={setRadiusM}
                        onCancel={endRadius}
                        onDone={endRadius}
                    />
                </div>
            )}
            {floodActive && (
                <div className='absolute top-32 left-1/2 z-10 -translate-x-1/2'>
                    <FloodUpdatePanel
                        point={floodPoint}
                        radiusM={floodM}
                        barangays={floodBarangays}
                        onPointChange={setFloodPoint}
                        onRadiusChange={setFloodM}
                        onCancel={endFlood}
                        onDone={endFlood}
                    />
                </div>
            )}
            {!simulating && <FloodUpdatesCard onSelect={onSelect} />}
            <MassEvacuationDialog
                open={confirmOpen}
                targets={massTargets}
                onOpenChange={setConfirmOpen}
                onDone={endMass}
            />

            <Map ref={mapRef} className='isolate' center={[122.07, 6.92]} zoom={11} theme='light'>
                <MapControls
                    position='bottom-left'
                    showFullscreen={true}
                    showReset={true}
                    onReset={handleResetView}
                />
                <FocusCenter centerId={focusCenterId} />
                {data && (
                    <>
                        <BarangayChoropleth
                            data={data}
                            selectedId={selectedId}
                            onSelect={massActive ? toggleMass : onSelect}
                            onHover={setHoveredId}
                            panelWidth={panelWidth}
                            skipInitialFit={focusCenterId != null}
                            disabled={radiusActive || floodActive}
                        />
                        {massActive &&
                            massIds.map((id) => {
                                const at = centroidOf(data, id)
                                return at ? (
                                    <MapMarker key={id} longitude={at[0]} latitude={at[1]}>
                                        <MarkerContent>
                                            <MapPin className='size-8 fill-red-600 text-white drop-shadow' />
                                        </MarkerContent>
                                    </MapMarker>
                                ) : null
                            })}
                        {/* Tooltip shown only while hovering a barangay. */}
                        {hoveredId != null && hoverCentroid && (
                            <BarangayTooltip
                                data={data}
                                id={hoveredId}
                                lngLat={hoverCentroid}
                            />
                        )}
                    </>
                )}
                {/* Primary hazard geometry — rendered after the choropleth so it
                    reads on top; the choropleth's fill is tuned thin (see
                    BarangayChoropleth) to read as an administrative overlay. */}
                <HazardZoneLayer
                    visible={layers.hazard}
                    colorBy={zoneColorMode}
                    visibleLevels={visibleLevels}
                />
                <EvacuationLayer visible={layers.evacuation} focusedBarangayId={selectedId} />
                {/* Animated rain over barangays currently getting rain — streak
                    density/speed escalate with the PAGASA band. */}
                <RainfallLayer data={data} visible={layers.rainfall} />
                {/* Pulsing red wash over barangays under an active evacuation. */}
                <EvacuationPulseLayer data={data} visible={layers.underEvacuation} />
                {/* Ping badge stays visible when zoomed out, where the wash is too small to see. */}
                <EvacuationPingLayer data={data} focusedBarangayId={selectedId} />
                {/* Point + radius evacuations, plus the circle being placed. */}
                <RadiusEvacuationLayer
                    visible={layers.underEvacuation}
                    draft={radiusActive && radiusPoint ? { ...radiusPoint, radiusM } : null}
                />
                {/* Reported flooding (violet), plus the circle being placed. */}
                <FloodUpdateLayer
                    visible={layers.flood}
                    draft={floodActive && floodPoint ? { ...floodPoint, radiusM: floodM } : null}
                />
                <OwnBarangayPin data={data} />
                {radiusActive && <MapPlacementClick onPlace={setRadiusPoint} />}
                {floodActive && <MapPlacementClick onPlace={setFloodPoint} />}
                {floodActive && floodPoint && (
                    <MapMarker
                        draggable
                        longitude={floodPoint.lng}
                        latitude={floodPoint.lat}
                        onDrag={setFloodPoint}
                        onDragEnd={setFloodPoint}
                    >
                        <MarkerContent>
                            <MapPin className='size-8 fill-violet-500 text-white drop-shadow' />
                        </MarkerContent>
                    </MapMarker>
                )}
                {radiusActive && radiusPoint && (
                    <MapMarker longitude={radiusPoint.lng} latitude={radiusPoint.lat}>
                        <MarkerContent>
                            <MapPin className='size-8 fill-red-600 text-white drop-shadow' />
                        </MarkerContent>
                    </MapMarker>
                )}
            </Map>
        </div>
    )
}

export default GISMap
