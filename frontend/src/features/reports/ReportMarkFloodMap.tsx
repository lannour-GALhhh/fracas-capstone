import { useEffect, useMemo, useState } from 'react'
import { MapPin } from 'lucide-react'
import { Map, MapControls, MapMarker, MarkerContent, useMap } from '@/common/ui/map'
import BarangayChoropleth from '@/features/gis/component/BarangayChoropleth'
import HazardZoneLayer from '@/features/gis/component/HazardZoneLayer'
import MapPlacementClick from '@/features/gis/component/MapPlacementClick'
import { useRiskMap } from '@/features/gis/hooks/useRiskMap'
import { SUSCEPTIBILITY_LAYER_KEYS } from '@/features/gis/constants/layers'
import { featureBoundsById } from '@/features/gis/utils/bounds'
import { affectedBarangays } from '@/features/evacuation/utils/affected'
import FloodUpdateLayer from '@/features/floodupdate/FloodUpdateLayer'
import FloodUpdatePanel, { type FloodPoint } from '@/features/floodupdate/FloodUpdatePanel'
import type { FloodReport } from './types'

const noop = () => {}
const DEFAULT_CENTER: FloodPoint = { lng: 122.07, lat: 6.92 }

const FlyTo = ({ lng, lat }: FloodPoint) => {
    const { map, isLoaded } = useMap()
    useEffect(() => {
        if (map && isLoaded) map.flyTo({ center: [lng, lat], zoom: 16, duration: 1200 })
    }, [map, isLoaded, lng, lat])
    return null
}

/**
 * Alternate verification: mark the flood on the map (violet circle) instead of linking an
 * existing event. Starts at the report's pin (or its barangay), then the operator sizes the
 * circle and fine-tunes the centre. Saving verifies the report and creates a pending event.
 */
const ReportMarkFloodMap = ({ report, onBack, onDone }: { report: FloodReport; onBack: () => void; onDone: () => void }) => {
    const { features } = useRiskMap()
    const reportPin = useMemo<FloodPoint | null>(
        () =>
            report.latitude != null && report.longitude != null
                ? { lat: report.latitude, lng: report.longitude }
                : null,
        [report.latitude, report.longitude],
    )
    const start = useMemo<FloodPoint>(() => {
        if (reportPin) return reportPin
        const box = features && report.barangay != null ? featureBoundsById(features, report.barangay) : null
        return box ? { lng: (box[0] + box[2]) / 2, lat: (box[1] + box[3]) / 2 } : DEFAULT_CENTER
    }, [reportPin, features, report.barangay])

    // The operator's adjusted centre; until they touch it, the start point stands.
    const [moved, setMoved] = useState<FloodPoint | null>(null)
    const point = moved ?? start
    const [radiusM, setRadiusM] = useState(300)
    const barangays = useMemo(
        () => affectedBarangays(features, point.lng, point.lat, radiusM),
        [features, point, radiusM],
    )

    return (
        <div className='relative h-[calc(100vh-6rem)] w-full overflow-hidden rounded-lg border'>
            <div className='absolute top-4 left-1/2 z-10 -translate-x-1/2'>
                <FloodUpdatePanel
                    point={point}
                    radiusM={radiusM}
                    barangays={barangays}
                    reportId={report.id}
                    onPointChange={setMoved}
                    onRadiusChange={setRadiusM}
                    onCancel={onBack}
                    onDone={onDone}
                />
            </div>
            <Map center={[start.lng, start.lat]} zoom={14} theme='light'>
                <MapControls position='bottom-left' showFullscreen />
                <FlyTo {...start} />
                {features && (
                    <BarangayChoropleth
                        data={features}
                        selectedId={null}
                        onSelect={noop}
                        onHover={noop}
                        panelWidth={0}
                        skipInitialFit
                        disabled
                    />
                )}
                <HazardZoneLayer visible colorBy='susceptibility' visibleLevels={SUSCEPTIBILITY_LAYER_KEYS} />
                <FloodUpdateLayer visible draft={{ ...point, radiusM }} />
                <MapPlacementClick onPlace={setMoved} />
                {reportPin && (
                    <MapMarker longitude={reportPin.lng} latitude={reportPin.lat} anchor='bottom'>
                        <MarkerContent>
                            <MapPin className='size-7 fill-red-600 text-white opacity-70 drop-shadow' />
                        </MarkerContent>
                    </MapMarker>
                )}
                <MapMarker draggable anchor='bottom' longitude={point.lng} latitude={point.lat} onDrag={setMoved} onDragEnd={setMoved}>
                    <MarkerContent>
                        <MapPin className='size-9 fill-violet-500 text-white drop-shadow' />
                    </MarkerContent>
                </MapMarker>
            </Map>
        </div>
    )
}

export default ReportMarkFloodMap
