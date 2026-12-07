/**
 * On-disk cache for the flood-susceptibility zones (~10 MB of GeoJSON).
 *
 * The payload is too big for the AsyncStorage query persister, and too big to
 * parse on the JS thread or pass to MapLibre as an object (which re-stringifies
 * it). So the raw response text is written to a file once, and the map is given
 * the file's URI: MapLibre reads and tiles it natively, off the JS thread.
 *
 * A tiny `/api/hazard-zones/version/` check decides whether the copy is current,
 * so the full download only happens on first use and after an admin GIS import.
 * Offline, the last good copy is used.
 */
import AsyncStorage from '@react-native-async-storage/async-storage'
import { File, Paths } from 'expo-file-system'

import apiClient from '@/core/apiClient'

/** Bump the suffix if the stored format changes. */
const VERSION_KEY = 'hazard-zones:version:v1'
/** Large payload on a possibly cold server cache: the default 15s timeout would abort it. */
const DOWNLOAD_TIMEOUT_MS = 90_000

/** One file per version, so a new version gets a new URI and MapLibre reloads it. */
const fileFor = (version: string) => new File(Paths.document, `hazard-zones-${version}.geojson`)

const getServerVersion = async (): Promise<string> => {
    const { data } = await apiClient.get<{ version: string }>('/api/hazard-zones/version/')
    return data.version
}

/** Fetch the zones as raw text: no JSON.parse on the JS thread. */
const downloadZones = async (): Promise<string> => {
    const { data } = await apiClient.get<string>('/api/hazard-zones/', {
        responseType: 'text',
        transformResponse: [(raw: string) => raw],
        timeout: DOWNLOAD_TIMEOUT_MS,
    })
    return data
}

const removeQuietly = (file: File) => {
    try {
        if (file.exists) file.delete()
    } catch {
        /* a stale file is harmless */
    }
}

/**
 * Make sure a current copy of the zones is on disk and return its `file://` URI.
 * Throws only when there is no usable copy at all (first use while offline).
 */
export const syncHazardZones = async (): Promise<string> => {
    const stored = await AsyncStorage.getItem(VERSION_KEY)
    const local = stored ? fileFor(stored) : null
    const localUri = local?.exists ? local.uri : null

    let version: string
    try {
        version = await getServerVersion()
    } catch (error) {
        if (localUri) return localUri // offline / server down: keep showing the last copy
        throw error
    }
    if (version === stored && localUri) return localUri

    const target = fileFor(version)
    removeQuietly(target) // a partial write from an interrupted earlier attempt
    try {
        target.write(await downloadZones())
    } catch (error) {
        removeQuietly(target)
        if (localUri) return localUri // the update failed; the old copy is still valid to show
        throw error
    }
    await AsyncStorage.setItem(VERSION_KEY, version)
    if (local && stored !== version) removeQuietly(local)
    return target.uri
}
