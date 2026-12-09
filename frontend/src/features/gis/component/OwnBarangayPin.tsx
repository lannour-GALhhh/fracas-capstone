import { Home } from 'lucide-react'
import { MapMarker, MarkerContent, MarkerTooltip } from '@/common/ui/map'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import { featureBoundsById } from '../utils/bounds'
import type { RiskFeatureCollection } from '../types/api'

/** Evac pins are 28px; this one is 15% larger so it stands out. */
const SIZE = 28 * 1.15

/** Purple pin on each barangay assigned to the signed-in account; stacks above every other marker. */
const OwnBarangayPin = ({ data }: { data: RiskFeatureCollection | null }) => {
    const { scope } = useBarangayScope()
    if (!data || !scope) return null

    return (
        <>
            {[...scope].map((id) => {
                const box = featureBoundsById(data, id)
                if (!box) return null
                return (
                    <MapMarker
                        key={id}
                        longitude={(box[0] + box[2]) / 2}
                        latitude={(box[1] + box[3]) / 2}
                        className='z-30!'
                    >
                        <MarkerContent>
                            <div
                                style={{ width: SIZE, height: SIZE }}
                                className='flex items-center justify-center rounded-full border-2 border-white bg-purple-600 shadow-lg'
                            >
                                <Home className='size-[18px] text-white' />
                            </div>
                        </MarkerContent>
                        <MarkerTooltip>Your barangay</MarkerTooltip>
                    </MapMarker>
                )
            })}
        </>
    )
}

export default OwnBarangayPin
