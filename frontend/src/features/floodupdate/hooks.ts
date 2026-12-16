import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { toast } from 'sonner'
import { createFloodUpdate, getFloodUpdates, resolveFloodUpdate } from './api'

export const floodUpdateKeys = { all: ['floodUpdates'] as const }

const REFRESH_MS = 30_000

export const useFloodUpdates = () =>
    useQuery({ queryKey: floodUpdateKeys.all, queryFn: getFloodUpdates, refetchInterval: REFRESH_MS })

/** Refresh everything a flood update touches: the circles, events and the report queue. */
const useInvalidate = () => {
    const queryClient = useQueryClient()
    return () => {
        queryClient.invalidateQueries({ queryKey: floodUpdateKeys.all })
        queryClient.invalidateQueries({ queryKey: ['floodEvents'] })
        queryClient.invalidateQueries({ queryKey: ['floodReports'] })
    }
}

export const useCreateFloodUpdate = () => {
    const invalidate = useInvalidate()
    return useMutation({
        mutationFn: createFloodUpdate,
        onSuccess: (update, vars) => {
            invalidate()
            toast.success(vars.report ? 'Report verified · flood marked' : 'Flood marked on the map', {
                description: `A pending flood event was created. It resolves automatically in 24 hours.`,
            })
            return update
        },
        onError: (error) =>
            toast.error('Couldn’t mark the flood', {
                description:
                    (isAxiosError(error) && error.response?.status === 400
                        ? (error.response.data?.detail ?? Object.values(error.response.data ?? {}).flat()[0])
                        : null) ?? 'Nothing was saved. Please try again.',
            }),
    })
}

export const useResolveFloodUpdate = () => {
    const invalidate = useInvalidate()
    return useMutation({
        mutationFn: resolveFloodUpdate,
        onSuccess: () => {
            invalidate()
            toast.success('Flood resolved', { description: 'The circle was removed from the map.' })
        },
        onError: () => toast.error('Couldn’t resolve the flood', { description: 'Please try again.' }),
    })
}
