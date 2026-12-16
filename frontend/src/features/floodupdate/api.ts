import apiClient from '@/app/apiClient'
import type { CreateFloodUpdateInput, FloodUpdate } from './types'

export const getFloodUpdates = async (): Promise<FloodUpdate[]> => {
    const { data } = await apiClient.get<FloodUpdate[]>('/api/flood-updates/')
    return data
}

export const createFloodUpdate = async (input: CreateFloodUpdateInput): Promise<FloodUpdate> => {
    const { data } = await apiClient.post<FloodUpdate>('/api/flood-updates/', input)
    return data
}

export const resolveFloodUpdate = async (id: number): Promise<FloodUpdate> => {
    const { data } = await apiClient.post<FloodUpdate>(`/api/flood-updates/${id}/resolve/`)
    return data
}
