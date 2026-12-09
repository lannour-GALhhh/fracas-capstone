import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { toast } from 'sonner'
import { useAuth } from '@/features/auth/context/useAuth'
import {
    declareRadiusEvacuation,
    getRadiusEvacuations,
    getRadiusHistory,
    previewRadiusEvacuation,
    standDownRadiusEvacuation,
} from '../api/radiusApi'
import { MAX_RADIUS_M, MIN_RADIUS_M } from '../types/radius'

const radiusKeys = {
    active: (mine = false) =>
        (mine ? ['evacuation', 'radius', 'active', 'mine'] : ['evacuation', 'radius', 'active']) as string[],
    activeAll: ['evacuation', 'radius', 'active'] as const,
    history: ['evacuation', 'radius', 'history'] as const,
}

const REFRESH_MS = 30_000

export const useRadiusEvacuations = (mine = false) => {
    const { isOperator } = useAuth()
    return useQuery({
        queryKey: radiusKeys.active(mine),
        queryFn: () => getRadiusEvacuations(mine),
        refetchInterval: REFRESH_MS,
        enabled: isOperator,
    })
}

export const useRadiusHistory = () =>
    useQuery({ queryKey: radiusKeys.history, queryFn: getRadiusHistory })

export const useDeclareRadiusEvacuation = () => {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: declareRadiusEvacuation,
        onSuccess: (evac) => {
            queryClient.invalidateQueries({ queryKey: radiusKeys.activeAll })
            toast.success('Point evacuation declared', {
                description: `${evac.radius_m.toLocaleString()} m around the marked point · ${
                    evac.barangays.map((b) => b.name).join(', ') || 'no barangay'
                }.`,
            })
        },
        onError: (error) =>
            toast.error('Couldn’t declare the evacuation', {
                description:
                    (isAxiosError(error) && error.response?.status === 400
                        ? error.response.data?.detail
                        : null) ?? 'Nothing was sent. Please try again.',
            }),
    })
}

export const useStandDownRadiusEvacuation = () => {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: standDownRadiusEvacuation,
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: radiusKeys.activeAll })
            queryClient.invalidateQueries({ queryKey: radiusKeys.history })
            toast.success('Point evacuation stood down')
        },
        onError: () => toast.error('Couldn’t stand down the evacuation', { description: 'Please try again.' }),
    })
}

const PREVIEW_DEBOUNCE_MS = 250

/** Server-checked preview of the circle being placed (debounced while it is dragged/resized). */
export const useRadiusPreview = (point: { lat: number; lng: number } | null, radiusM: number) => {
    const [settled, setSettled] = useState({ point, radiusM })
    useEffect(() => {
        const t = setTimeout(() => setSettled({ point, radiusM }), PREVIEW_DEBOUNCE_MS)
        return () => clearTimeout(t)
    }, [point, radiusM])
    const target = settled.point
    return useQuery({
        queryKey: ['evacuation', 'radius', 'preview', target?.lat, target?.lng, settled.radiusM],
        queryFn: () =>
            previewRadiusEvacuation({ lat: target!.lat, lng: target!.lng, radius_m: settled.radiusM }),
        enabled: target !== null && settled.radiusM >= MIN_RADIUS_M && settled.radiusM <= MAX_RADIUS_M,
        placeholderData: keepPreviousData,
        staleTime: 60_000,
    })
}
