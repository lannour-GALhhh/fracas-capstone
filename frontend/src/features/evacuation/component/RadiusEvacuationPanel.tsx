import { useState } from 'react'
import { AlertCircle, Crosshair, MapPin, Siren, X } from 'lucide-react'
import { cn } from '@/common/utils/utils'
import { Badge } from '@/common/ui/badge'
import { Button } from '@/common/ui/button'
import { Card } from '@/common/ui/card'
import { Input } from '@/common/ui/input'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import { useDeclareRadiusEvacuation, useRadiusPreview } from '../hooks/useRadiusEvacuations'
import ConfirmDeclareDialog from './ConfirmDeclareDialog'
import { MAX_RADIUS_M, MIN_RADIUS_M } from '../types/radius'

interface Props {
    /** Placed centre, or null until the operator clicks the map. */
    point: { lng: number; lat: number } | null
    radiusM: number
    /** Barangays the circle currently touches (live preview). */
    barangays: { id: number; name: string }[]
    onRadiusChange: (m: number) => void
    onCancel: () => void
    onDone: () => void
}

const Coord = ({ label, value }: { label: string; value: number }) => (
    <div className='bg-muted/50 flex flex-1 flex-col rounded-lg px-2.5 py-1.5'>
        <span className='text-muted-foreground text-[11px]'>{label}</span>
        <span className='font-mono text-sm font-medium tabular-nums'>{value.toFixed(5)}°</span>
    </div>
)

/** Floating form for a point evacuation: place on the map, size it, declare. */
const RadiusEvacuationPanel = ({
    point,
    radiusM,
    barangays,
    onRadiusChange,
    onCancel,
    onDone,
}: Props) => {
    const declare = useDeclareRadiusEvacuation()
    const [confirming, setConfirming] = useState(false)
    const valid = radiusM >= MIN_RADIUS_M && radiusM <= MAX_RADIUS_M
    const preview = useRadiusPreview(point, radiusM)
    // Server verdict on this account's barangay scope (always "allowed" when unrestricted).
    const scopeError = preview.data && !preview.data.allowed ? preview.data.error : null
    const shown = preview.data?.barangays ?? barangays
    // Only accounts limited to some barangays have an overlap budget.
    const { scope } = useBarangayScope()
    const overlap = scope && point ? preview.data : null
    const overLimit = !!overlap && overlap.neighbor_share >= overlap.limit

    return (
        <Card className='w-80 gap-3 p-4 shadow-lg'>
            <div className='flex items-center justify-between'>
                <h3 className='flex items-center gap-2 text-sm font-semibold'>
                    <Crosshair className='size-4 text-red-600' />
                    Point evacuation
                </h3>
                <Button variant='ghost' size='icon-sm' aria-label='Cancel' onClick={onCancel}>
                    <X className='size-4' />
                </Button>
            </div>

            <div className='flex flex-col gap-1.5'>
                <span className='flex items-center gap-1.5 text-xs font-medium'>
                    <MapPin className='size-3.5' /> Centre
                </span>
                {point ? (
                    <div className='flex gap-2'>
                        <Coord label='Latitude' value={point.lat} />
                        <Coord label='Longitude' value={point.lng} />
                    </div>
                ) : (
                    <p className='text-muted-foreground bg-muted/50 rounded-lg px-2.5 py-2 text-xs'>
                        Click the map to place the centre.
                    </p>
                )}
            </div>

            <label className='flex flex-col gap-1 text-xs font-medium'>
                Radius (metres)
                <div className='flex items-center gap-2'>
                    <input
                        type='range'
                        className='flex-1 accent-red-600'
                        min={MIN_RADIUS_M}
                        max={3000}
                        step={50}
                        value={Math.min(radiusM, 3000)}
                        onChange={(e) => onRadiusChange(Number(e.target.value))}
                    />
                    <Input
                        type='number'
                        className='w-24'
                        min={MIN_RADIUS_M}
                        max={MAX_RADIUS_M}
                        value={radiusM}
                        onChange={(e) => onRadiusChange(Number(e.target.value))}
                    />
                </div>
            </label>

            {point && (
                <div className='flex flex-col gap-1.5'>
                    <span className='text-xs font-medium'>
                        Affected barangays ({shown.length})
                    </span>
                    {shown.length ? (
                        <div className='flex max-h-24 flex-wrap gap-1 overflow-y-auto'>
                            {shown.map((b) => (
                                <Badge
                                    key={b.id}
                                    variant={'role' in b && b.role === 'blocked' ? 'destructive' : 'secondary'}
                                >
                                    {b.name}
                                </Badge>
                            ))}
                        </div>
                    ) : (
                        <p className='text-muted-foreground text-xs'>
                            Outside every mapped barangay.
                        </p>
                    )}
                </div>
            )}

            {overlap && (
                <div
                    className={cn('flex flex-col gap-1.5', !overLimit && 'opacity-70')}
                    role='progressbar'
                    aria-label='Evacuation Overlap'
                    aria-valuemin={0}
                    aria-valuemax={Math.round(overlap.limit * 100)}
                    aria-valuenow={Math.round(overlap.neighbor_share * 100)}
                >
                    <div
                        className={cn(
                            'flex items-center justify-between text-xs font-medium',
                            overLimit ? 'text-destructive' : 'text-muted-foreground',
                        )}
                    >
                        <span>Evacuation Overlap</span>
                        <span className='tabular-nums'>
                            {Math.round(overlap.neighbor_share * 100)}% / {Math.round(overlap.limit * 100)}%
                        </span>
                    </div>
                    <div className='bg-muted h-2 w-full overflow-hidden rounded-full'>
                        <div
                            className={cn(
                                'h-full rounded-full transition-[width]',
                                overLimit ? 'bg-destructive' : 'bg-muted-foreground/50',
                            )}
                            style={{ width: `${Math.min(overlap.neighbor_share / overlap.limit, 1) * 100}%` }}
                        />
                    </div>
                </div>
            )}
            {scopeError && (
                <p role='alert' className='text-destructive flex items-start gap-1.5 text-xs'>
                    <AlertCircle className='mt-0.5 size-3.5 shrink-0' />
                    {scopeError}
                </p>
            )}

            <Button
                variant='destructive'
                className='cursor-pointer'
                disabled={!point || !valid || declare.isPending || !!scopeError}
                onClick={() => setConfirming(true)}
            >
                <Siren className='size-4' />
                {declare.isPending ? 'Declaring…' : 'Declare evacuation'}
            </Button>

            <ConfirmDeclareDialog
                open={confirming}
                target={
                    shown.length
                        ? `${shown.length} barangay${shown.length > 1 ? 's' : ''} within ${radiusM} m`
                        : `the ${radiusM} m radius`
                }
                pending={declare.isPending}
                onOpenChange={setConfirming}
                onConfirm={() =>
                    point &&
                    declare.mutate(
                        { lat: point.lat, lng: point.lng, radius_m: radiusM },
                        { onSuccess: onDone, onSettled: () => setConfirming(false) },
                    )
                }
            />
        </Card>
    )
}

export default RadiusEvacuationPanel
