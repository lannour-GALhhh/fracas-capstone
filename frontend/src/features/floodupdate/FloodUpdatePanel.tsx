import { useState } from 'react'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Droplets, MapPin, X } from 'lucide-react'
import { Badge } from '@/common/ui/badge'
import { Button } from '@/common/ui/button'
import { Card } from '@/common/ui/card'
import { Input } from '@/common/ui/input'
import { cn } from '@/common/utils/utils'
import ScopeCheck from '@/features/evacuation/component/ScopeCheck'
import { useRadiusPreview } from '@/features/evacuation/hooks/useRadiusEvacuations'
import { useCreateFloodUpdate } from './hooks'
import { FLOOD_COLOR, MAX_FLOOD_RADIUS_M, MIN_FLOOD_RADIUS_M } from './types'

export interface FloodPoint {
    lng: number
    lat: number
}

const M_PER_DEG_LAT = 111_320
const STEPS = [1, 5, 25, 100] as const

/** Move a point by metres east/north. */
const nudge = (p: FloodPoint, eastM: number, northM: number): FloodPoint => ({
    lat: p.lat + northM / M_PER_DEG_LAT,
    lng: p.lng + eastM / (M_PER_DEG_LAT * Math.cos((p.lat * Math.PI) / 180)),
})

interface Props {
    /** Placed centre, or null until the operator clicks the map. */
    point: FloodPoint | null
    radiusM: number
    /** Barangays the circle touches (from the client-side preview). */
    barangays: { id: number; name: string }[]
    /** Resident report being verified by this update, if any. */
    reportId?: number
    onPointChange: (p: FloodPoint) => void
    onRadiusChange: (m: number) => void
    onCancel: () => void
    onDone: () => void
}

const CoordInput = ({ label, value, onCommit }: { label: string; value: number; onCommit: (v: number) => void }) => {
    // Free typing while focused; the (possibly dragged) point wins otherwise.
    const [draft, setDraft] = useState<string | null>(null)
    return (
        <label className='bg-muted/50 flex flex-1 flex-col rounded-lg px-2.5 py-1.5'>
            <span className='text-muted-foreground text-[11px]'>{label}</span>
            <input
                className='w-full bg-transparent font-mono text-sm font-medium tabular-nums outline-none'
                inputMode='decimal'
                value={draft ?? value.toFixed(6)}
                onFocus={(e) => e.currentTarget.select()}
                onChange={(e) => {
                    setDraft(e.target.value)
                    const n = Number(e.target.value)
                    if (e.target.value.trim() !== '' && Number.isFinite(n)) onCommit(n)
                }}
                onBlur={() => setDraft(null)}
            />
        </label>
    )
}

/** Floating form to mark a flood: place, size and fine-tune the violet circle, then submit. */
const FloodUpdatePanel = ({
    point,
    radiusM,
    barangays,
    reportId,
    onPointChange,
    onRadiusChange,
    onCancel,
    onDone,
}: Props) => {
    const create = useCreateFloodUpdate()
    const [step, setStep] = useState<(typeof STEPS)[number]>(5)
    const [name, setName] = useState('')
    const valid = radiusM >= MIN_FLOOD_RADIUS_M && radiusM <= MAX_FLOOD_RADIUS_M
    // Same server-side scope check as a point evacuation (always allowed when unrestricted).
    const preview = useRadiusPreview(point, radiusM)
    const scopeError = !!preview.data && !preview.data.allowed
    const shown = preview.data?.barangays ?? barangays

    const move = (east: number, north: number) => point && onPointChange(nudge(point, east * step, north * step))
    const arrow = (Icon: typeof ArrowUp, label: string, east: number, north: number, className?: string) => (
        <Button
            variant='outline'
            size='icon-sm'
            aria-label={`Move ${label} ${step} m`}
            className={cn('cursor-pointer', className)}
            disabled={!point}
            onClick={() => move(east, north)}
        >
            <Icon className='size-4' />
        </Button>
    )

    return (
        <Card className='w-80 gap-3 p-4 shadow-lg'>
            <div className='flex items-center justify-between'>
                <h3 className='flex items-center gap-2 text-sm font-semibold'>
                    <Droplets className='size-4' style={{ color: FLOOD_COLOR }} />
                    {reportId ? 'Verify report · mark flood' : 'Mark flood on map'}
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
                    <>
                        <div className='flex gap-2'>
                            <CoordInput label='Latitude' value={point.lat} onCommit={(lat) => onPointChange({ ...point, lat })} />
                            <CoordInput label='Longitude' value={point.lng} onCommit={(lng) => onPointChange({ ...point, lng })} />
                        </div>
                        <p className='text-muted-foreground text-[11px]'>
                            Drag the pin, click the map, or fine-tune with the arrows.
                        </p>
                        <div className='flex items-center gap-3'>
                            <div className='grid grid-cols-3 gap-1'>
                                <span />
                                {arrow(ArrowUp, 'north', 0, 1)}
                                <span />
                                {arrow(ArrowLeft, 'west', -1, 0)}
                                <span className='flex items-center justify-center'>
                                    <span className='size-1.5 rounded-full' style={{ background: FLOOD_COLOR }} />
                                </span>
                                {arrow(ArrowRight, 'east', 1, 0)}
                                <span />
                                {arrow(ArrowDown, 'south', 0, -1)}
                                <span />
                            </div>
                            <div className='flex flex-col gap-1'>
                                <span className='text-muted-foreground text-[11px]'>Nudge per click</span>
                                <div className='flex gap-1'>
                                    {STEPS.map((s) => (
                                        <button
                                            key={s}
                                            type='button'
                                            onClick={() => setStep(s)}
                                            className={cn(
                                                'cursor-pointer rounded-md border px-2 py-1 text-xs tabular-nums',
                                                s === step ? 'border-violet-500 bg-violet-100 text-violet-800' : 'hover:bg-muted',
                                            )}
                                        >
                                            {s} m
                                        </button>
                                    ))}
                                </div>
                            </div>
                        </div>
                    </>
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
                        className='flex-1 accent-violet-500'
                        min={MIN_FLOOD_RADIUS_M}
                        max={2000}
                        step={25}
                        value={Math.min(radiusM, 2000)}
                        onChange={(e) => onRadiusChange(Number(e.target.value))}
                    />
                    <Input
                        type='number'
                        className='w-24'
                        min={MIN_FLOOD_RADIUS_M}
                        max={MAX_FLOOD_RADIUS_M}
                        value={radiusM}
                        onChange={(e) => onRadiusChange(Number(e.target.value))}
                    />
                </div>
            </label>

            <label className='flex flex-col gap-1 text-xs font-medium'>
                Label (optional)
                <Input value={name} maxLength={120} placeholder='e.g. Corner of Gov. Lim Ave' onChange={(e) => setName(e.target.value)} />
            </label>

            {point && (
                <div className='flex flex-col gap-1.5'>
                    <span className='text-xs font-medium'>Affected barangays ({shown.length})</span>
                    {shown.length ? (
                        <div className='flex max-h-20 flex-wrap gap-1 overflow-y-auto'>
                            {shown.map((b) => (
                                <Badge key={b.id} variant={'role' in b && b.role === 'blocked' ? 'destructive' : 'secondary'}>
                                    {b.name}
                                </Badge>
                            ))}
                        </div>
                    ) : (
                        <p className='text-muted-foreground text-xs'>Outside every mapped barangay.</p>
                    )}
                </div>
            )}

            <ScopeCheck preview={point ? preview.data : undefined} />

            <p className='text-muted-foreground text-[11px]'>
                A pending flood event is created for review, and the circle resolves itself after 24 hours.
            </p>

            <Button
                className='cursor-pointer text-white hover:opacity-90'
                style={{ background: FLOOD_COLOR }}
                disabled={!point || !valid || create.isPending || scopeError}
                onClick={() =>
                    point &&
                    create.mutate(
                        {
                            lat: point.lat,
                            lng: point.lng,
                            radius_m: radiusM,
                            ...(name.trim() && { name: name.trim() }),
                            ...(reportId && { report: reportId }),
                        },
                        { onSuccess: onDone },
                    )
                }
            >
                <Droplets className='size-4' />
                {create.isPending ? 'Saving…' : reportId ? 'Verify & mark flood' : 'Mark flood'}
            </Button>
        </Card>
    )
}

export default FloodUpdatePanel
