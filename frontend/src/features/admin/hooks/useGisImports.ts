import { useEffect, useRef } from 'react'
import { isCancel } from 'axios'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { cancelGisImport, detectHighRiskStreets, getActiveLayers, listGisImports, uploadGisImport } from '../api/gisImportApi'
import type { GisImportKind } from '../types/gisImport'
import { clearCache } from '@/common/utils/persistentCache'
import { BARANGAYS_CACHE_KEY, HAZARD_ZONES_CACHE_KEY } from '@/features/gis/api/gisApi'
import { adminKeys } from './queryKeys'

const ACTIVE = ['pending', 'running']

/** Recent imports; polls every 2s while one is still processing. */
export const useGisImports = () => {
    const queryClient = useQueryClient()
    const query = useQuery({
        queryKey: adminKeys.gisImports(),
        queryFn: listGisImports,
        refetchInterval: (q) => (q.state.data?.some((j) => ACTIVE.includes(j.status)) ? 2000 : false),
    })

    // When a running job finishes, tell the user and refresh every map layer.
    const seen = useRef<Map<number, string>>(new Map())
    useEffect(() => {
        for (const job of query.data ?? []) {
            const before = seen.current.get(job.id)
            seen.current.set(job.id, job.status)
            if (!before || !ACTIVE.includes(before)) continue
            if (job.status === 'succeeded') {
                toast.success('GIS import finished', { description: job.filename })
                // Drop the persisted geometry first so the refetch can't be served the old copy.
                void Promise.all([clearCache(BARANGAYS_CACHE_KEY), clearCache(HAZARD_ZONES_CACHE_KEY)]).then(() =>
                    queryClient.invalidateQueries({ queryKey: ['gis'] }),
                )
                queryClient.invalidateQueries({ queryKey: adminKeys.gisActive() })
            } else if (job.status === 'failed') {
                toast.error('GIS import failed', { description: job.message })
            }
        }
    }, [query.data, queryClient])

    return query
}

/** Upload a layer; `abort()` stops a transfer that is still in flight. */
export const useUploadGisImport = (onProgress?: (percent: number) => void) => {
    const queryClient = useQueryClient()
    const controller = useRef<AbortController | null>(null)
    const mutation = useMutation({
        mutationFn: ({ kind, file }: { kind: GisImportKind; file: File }) => {
            controller.current = new AbortController()
            return uploadGisImport(kind, file, onProgress, controller.current.signal)
        },
        onSuccess: () => {
            toast.success('Upload received', { description: 'Processing in the background.' })
            queryClient.invalidateQueries({ queryKey: adminKeys.gisImports() })
        },
        onError: (err: { response?: { data?: { detail?: string; file?: string[] } } }) => {
            if (isCancel(err)) {
                toast.info('Upload cancelled')
                return
            }
            const data = err.response?.data
            toast.error("Couldn't upload the file", {
                description: data?.detail ?? data?.file?.[0] ?? 'Please try again.',
            })
        },
    })
    return { ...mutation, abort: () => controller.current?.abort() }
}

/** Cancel a job that is processing on the server, freeing the slot for a new upload. */
export const useCancelGisImport = () => {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: cancelGisImport,
        onSuccess: () => toast.info('Processing cancelled', { description: 'The layer in use was left unchanged.' }),
        onError: (err: { response?: { data?: { detail?: string } } }) =>
            toast.error("Couldn't cancel", { description: err.response?.data?.detail ?? 'Please try again.' }),
        onSettled: () => queryClient.invalidateQueries({ queryKey: adminKeys.gisImports() }),
    })
}

/** Files currently in use per layer. */
export const useActiveLayers = () =>
    useQuery({ queryKey: adminKeys.gisActive(), queryFn: getActiveLayers })

export const useDetectStreets = () => {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: detectHighRiskStreets,
        onSuccess: () => {
            toast.success('Street detection started', { description: 'Searching OpenStreetMap in the background.' })
            queryClient.invalidateQueries({ queryKey: adminKeys.gisImports() })
        },
        onError: (err: { response?: { data?: { detail?: string } } }) =>
            toast.error("Couldn't start street detection", {
                description: err.response?.data?.detail ?? 'Please try again.',
            }),
    })
}
