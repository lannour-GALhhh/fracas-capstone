import { Siren } from 'lucide-react'
import { Badge } from '@/common/ui/badge'
import { Card } from '@/common/ui/card'
import LoadingCard from '@/common/components/LoadingCard'
import ErrorState from '@/common/components/ErrorState'
import { useActiveEvacuations } from '../hooks/useActiveEvacuations'
import EvacuationCard from './EvacuationCard'
import RadiusEvacuationCard from './RadiusEvacuationCard'
import { useRadiusEvacuations } from '../hooks/useRadiusEvacuations'

/** Live cards for every open evacuation's roster progress. */
const ActiveEvacuationsList = () => {
    const { data, isLoading, isError, refetch } = useActiveEvacuations(true)
    const evacuations = data ?? []
    const radius = useRadiusEvacuations(true).data ?? []

    return (
        <section className='mt-6'>
            <div className='flex flex-wrap items-center justify-between gap-2'>
                <h2 className='text-sm font-semibold'>Active evacuations</h2>
                {!isLoading && !isError && (
                    <Badge variant='secondary' className='h-6'>
                        {evacuations.length + radius.length} active
                    </Badge>
                )}
            </div>

            <div className='mt-3 flex flex-col gap-3'>
                {isLoading && <LoadingCard />}
                {isError && (
                    <ErrorState
                        variant='inline'
                        title='Evacuations unavailable'
                        message='We couldn’t load the active evacuations. It should be back after a quick retry.'
                        onRetry={() => refetch()}
                    />
                )}
                {!isLoading && !isError && evacuations.length + radius.length === 0 && (
                    <Card className='items-center gap-2 py-12 text-center'>
                        <Siren className='text-muted-foreground size-8' />
                        <p className='font-medium'>No active evacuations</p>
                        <p className='text-muted-foreground max-w-sm text-sm'>
                            When a barangay turns critical or an operator pings one, it appears here
                            with live evacuation tracking.
                        </p>
                    </Card>
                )}
                {evacuations.map((evac) => (
                    <EvacuationCard key={evac.evacuation_id} evac={evac} />
                ))}
                {radius.map((evac) => (
                    <RadiusEvacuationCard key={`radius-${evac.id}`} evac={evac} />
                ))}
            </div>
        </section>
    )
}

export default ActiveEvacuationsList
