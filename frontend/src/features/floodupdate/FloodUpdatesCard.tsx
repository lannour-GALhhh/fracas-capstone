import { formatDistanceToNowStrict } from 'date-fns'
import { CheckCircle2, Droplets } from 'lucide-react'
import { Button } from '@/common/ui/button'
import { Card } from '@/common/ui/card'
import { useAuth } from '@/features/auth/context/useAuth'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import { useFloodUpdates, useResolveFloodUpdate } from './hooks'
import { FLOOD_COLOR } from './types'

/** Active flood circles, each with a "Flood resolved" action for operators. */
const FloodUpdatesCard = ({ onSelect }: { onSelect: (barangayId: number) => void }) => {
    const { isOperator } = useAuth()
    const { canAct } = useBarangayScope()
    const { data } = useFloodUpdates()
    const resolve = useResolveFloodUpdate()
    if (!data?.length) return null

    return (
        <Card size='sm' className='absolute bottom-4 left-16 z-2 w-72 gap-2 border-violet-200 bg-violet-50 px-3 py-3 text-violet-950'>
            <div className='flex items-center gap-2 text-sm font-semibold' style={{ color: '#6d28d9' }}>
                <Droplets className='size-4' />
                Flooding reported
                <span className='ml-auto rounded-full px-2 py-0.5 text-xs text-white' style={{ background: FLOOD_COLOR }}>
                    {data.length}
                </span>
            </div>
            <div className='flex max-h-60 flex-col gap-2 overflow-y-auto'>
                {data.map((u) => (
                    <div key={u.id} className='flex flex-col gap-1.5 rounded-lg border border-violet-200 bg-white/70 p-2'>
                        <button
                            type='button'
                            disabled={!u.origin_barangay}
                            onClick={() => u.origin_barangay && onSelect(u.origin_barangay.id)}
                            className='cursor-pointer text-left text-sm font-medium'
                        >
                            {u.name || u.origin_barangay?.name || 'Marked area'} · {u.radius_m.toLocaleString()} m
                        </button>
                        <span className='text-xs text-violet-900/70'>
                            Auto-resolves in {formatDistanceToNowStrict(new Date(u.expires_at))}
                        </span>
                        {isOperator && (!u.origin_barangay || canAct(u.origin_barangay.id)) && (
                            <Button
                                size='sm'
                                variant='outline'
                                className='cursor-pointer border-violet-300 text-violet-800 hover:bg-violet-100'
                                disabled={resolve.isPending}
                                onClick={() => resolve.mutate(u.id)}
                            >
                                <CheckCircle2 className='size-4' />
                                Flood resolved
                            </Button>
                        )}
                    </div>
                ))}
            </div>
        </Card>
    )
}

export default FloodUpdatesCard
