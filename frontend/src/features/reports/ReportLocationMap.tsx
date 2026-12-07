import { useEffect } from 'react'
import { ArrowLeft, MapPin } from 'lucide-react'
import { Button } from '@/common/ui/button'
import { Map, MapControls, MapMarker, MarkerContent, useMap } from '@/common/ui/map'
import BarangayChoropleth from '@/features/gis/component/BarangayChoropleth'
import HazardZoneLayer from '@/features/gis/component/HazardZoneLayer'
import { useRiskMap } from '@/features/gis/hooks/useRiskMap'
import { SUSCEPTIBILITY_LAYER_KEYS } from '@/features/gis/constants/layers'
import type { FloodReport } from './types'

type PinnedReport = FloodReport & { latitude: number; longitude: number }

const noop = () => {}

/** Flies the camera to the pinned point once the map is ready. Renders nothing. */
const FlyTo = ({ lng, lat }: { lng: number; lat: number }) => {
    const { map, isLoaded } = useMap()
    useEffect(() => {
        if (map && isLoaded) map.flyTo({ center: [lng, lat], zoom: 16, duration: 1200 })
    }, [map, isLoaded, lng, lat])
    return null
}

/** The FRACAS map, pinned at where a resident sent a report from. */
const ReportLocationMap = ({ report, onBack }: { report: PinnedReport; onBack: () => void }) => {
    const { features } = useRiskMap()
    const { latitude: lat, longitude: lng } = report

    return (
        <div className='relative h-[calc(100vh-6rem)] w-full overflow-hidden rounded-lg border'>
            <Map center={[lng, lat]} zoom={14} theme='light'>
                <MapControls position='bottom-left' showFullscreen />
                <FlyTo lng={lng} lat={lat} />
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
                <MapMarker longitude={lng} latitude={lat} anchor='bottom'>
                    <MarkerContent className='flex cursor-default flex-col items-center'>
                        <div className='bg-popover text-popover-foreground mb-1 flex flex-col items-center gap-2 rounded-md border p-3 shadow-md'>
                            <div className='text-center'>
                                <p className='text-muted-foreground text-[11px]'>Reported from</p>
                                <p className='text-sm font-semibold whitespace-nowrap'>
                                    {report.barangay_name ?? 'Unknown barangay'}
                                </p>
                            </div>
                            <Button size='sm' variant='outline' className='cursor-pointer' onClick={onBack}>
                                <ArrowLeft className='size-4' />
                                Back to report
                            </Button>
                        </div>
                        <MapPin className='size-9 fill-red-600 text-white drop-shadow' />
                    </MarkerContent>
                </MapMarker>
            </Map>
        </div>
    )
}

export default ReportLocationMap
