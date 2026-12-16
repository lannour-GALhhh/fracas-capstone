import { useEffect } from 'react'
import { useMap } from '@/common/ui/map'

/** While mounted, a map click reports its coordinates (crosshair cursor). */
const MapPlacementClick = ({ onPlace }: { onPlace: (p: { lng: number; lat: number }) => void }) => {
    const { map } = useMap()
    useEffect(() => {
        if (!map) return
        const canvas = map.getCanvas()
        // Pointer by default; the grab hand only while dragging the map.
        const point = () => (canvas.style.cursor = 'pointer')
        const grab = () => (canvas.style.cursor = 'grabbing')
        point()
        map.on('mousemove', point)
        map.on('mousedown', grab)
        map.on('mouseup', point)
        map.on('dragend', point)
        const handle = (e: { lngLat: { lng: number; lat: number } }) =>
            onPlace({ lng: e.lngLat.lng, lat: e.lngLat.lat })
        map.on('click', handle)
        return () => {
            map.off('click', handle)
            map.off('mousemove', point)
            map.off('mousedown', grab)
            map.off('mouseup', point)
            map.off('dragend', point)
            canvas.style.cursor = ''
        }
    }, [map, onPlace])
    return null
}

export default MapPlacementClick
