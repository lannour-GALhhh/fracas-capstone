import { Badge } from '@/common/ui/badge'
import { Button } from '@/common/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/common/ui/card'
import { Switch } from '@/common/ui/switch'
import { useSetPausedJobs } from '../../hooks/useSystem'
import type { CadenceEntry } from '../../types/system'

/**
 * Scheduled jobs with a pause switch each. Pausing frees the worker for heavy one-off work
 * (e.g. a big GIS import); a run already in progress still finishes.
 */
const CadenceList = ({ cadence }: { cadence: CadenceEntry[] }) => {
    const setPaused = useSetPausedJobs()
    const paused = cadence.filter((e) => e.paused).map((e) => e.task)
    const allPaused = paused.length === cadence.length

    const toggle = (task: string, enabled: boolean) =>
        setPaused.mutate(enabled ? paused.filter((t) => t !== task) : [...paused, task])

    return (
        <Card>
            <CardHeader className='flex flex-row items-start justify-between gap-3'>
                <div className='flex flex-col gap-1.5'>
                    <CardTitle>Scheduled jobs</CardTitle>
                    <CardDescription>
                        Pause automatic jobs to give the server's full capacity to a GIS import. Manual actions
                        still work while paused.
                    </CardDescription>
                </div>
                <Button
                    size='sm'
                    variant={allPaused ? 'default' : 'outline'}
                    disabled={setPaused.isPending}
                    onClick={() => setPaused.mutate(allPaused ? [] : cadence.map((e) => e.task))}
                >
                    {allPaused ? 'Resume all' : 'Pause all'}
                </Button>
            </CardHeader>
            <CardContent className='flex flex-col gap-3'>
                {cadence.map((entry) => (
                    <div key={entry.task} className='flex items-center justify-between gap-3 text-sm'>
                        <div className='flex min-w-0 flex-col'>
                            <span className='flex items-center gap-2'>
                                <span className='truncate font-mono text-xs'>{entry.task}</span>
                                {entry.running && <Badge variant='secondary'>Running</Badge>}
                                {entry.paused && <Badge variant='outline'>Paused</Badge>}
                            </span>
                            <span className='text-xs text-muted-foreground'>{entry.cadence}</span>
                        </div>
                        <Switch
                            checked={!entry.paused}
                            disabled={setPaused.isPending}
                            onCheckedChange={(enabled) => toggle(entry.task, enabled)}
                            aria-label={`${entry.paused ? 'Resume' : 'Pause'} ${entry.task}`}
                        />
                    </div>
                ))}
            </CardContent>
        </Card>
    )
}

export default CadenceList
