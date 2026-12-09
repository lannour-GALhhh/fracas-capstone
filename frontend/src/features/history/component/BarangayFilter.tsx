import { MapPin } from 'lucide-react'
import { useBarangayScope } from '@/features/auth/hooks/useBarangayScope'
import { useBarangayOptions } from '@/features/accounts/hooks/useBarangayOptions'
import BarangayMultiSelect from './BarangayMultiSelect'

interface Props {
    value: number[]
    onConfirm: (ids: number[]) => void
}

/**
 * Barangay filter for list pages. Barangay-based accounts get a fixed,
 * non-adjustable label of the barangay they answer for; everyone else
 * gets the multi-select.
 */
const BarangayFilter = ({ value, onConfirm }: Props) => {
    const { scope } = useBarangayScope()
    const options = useBarangayOptions()

    if (scope) {
        const names = options.filter((o) => scope.has(o.id)).map((o) => o.name)
        return (
            <div
                className='flex h-8 w-56 items-center gap-2 rounded-lg border bg-muted/40 px-2.5 text-sm'
                title='Your account is limited to this barangay'
            >
                <MapPin className='size-4 shrink-0 text-black/50' />
                <span className='truncate'>{names.join(', ') || 'Your barangay'}</span>
            </div>
        )
    }
    return <BarangayMultiSelect options={options} value={value} onConfirm={onConfirm} />
}

export default BarangayFilter
