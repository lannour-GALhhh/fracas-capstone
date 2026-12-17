import { AlertCircle } from 'lucide-react'
import { cn } from '@/common/utils/utils'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import type { RadiusPreview } from '../types/radius'

interface Props {
    /** Server verdict from useRadiusPreview, if the circle has been placed. */
    preview: RadiusPreview | undefined
}

/** Neighbour-overlap meter and out-of-scope error for a circle placed by a scoped operator. */
const ScopeCheck = ({ preview }: Props) => {
    // Only accounts limited to some barangays have an overlap budget.
    const { scope } = useBarangayScope()
    const overlap = scope ? preview : undefined
    const overLimit = !!overlap && overlap.neighbor_share >= overlap.limit
    const error = preview && !preview.allowed ? preview.error : null

    return (
        <>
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
                        <span>Overlap with neighboring barangays</span>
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
            {error && (
                <p role='alert' className='text-destructive flex items-start gap-1.5 text-xs'>
                    <AlertCircle className='mt-0.5 size-3.5 shrink-0' />
                    {error}
                </p>
            )}
        </>
    )
}

export default ScopeCheck
