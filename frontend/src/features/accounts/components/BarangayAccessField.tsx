import { Button } from '@/common/ui/button'
import { Field, FieldDescription, FieldLabel } from '@/common/ui/field'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/common/ui/select'
import { useBarangayOptions } from '../hooks/useBarangayOptions'

interface Props {
    /** True = limited to `ids`; false = may act in every barangay. */
    restricted: boolean
    ids: number[]
    onChange: (restricted: boolean, ids: number[]) => void
    error?: string
}

/** Chooses whether an account acts in all barangays or in exactly one. */
const BarangayAccessField = ({ restricted, ids, onChange, error }: Props) => {
    const options = useBarangayOptions()
    return (
        <Field>
            <FieldLabel>Barangay access</FieldLabel>
            <div className='flex gap-2'>
                <Button
                    type='button'
                    variant={restricted ? 'outline' : 'default'}
                    onClick={() => onChange(false, [])}
                >
                    All barangays
                </Button>
                <Button
                    type='button'
                    variant={restricted ? 'default' : 'outline'}
                    onClick={() => onChange(true, ids)}
                >
                    One barangay
                </Button>
            </div>
            {restricted && (
                <Select
                    value={ids[0] != null ? String(ids[0]) : null}
                    onValueChange={(v) => v && onChange(true, [Number(v)])}
                >
                    <SelectTrigger className='w-full'>
                        <SelectValue placeholder='Select a barangay'>
                            {(v) => options.find((o) => String(o.id) === v)?.name ?? 'Select a barangay'}
                        </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                        {options.map((o) => (
                            <SelectItem key={o.id} value={String(o.id)}>
                                {o.name}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            )}
            {error && <FieldDescription className='text-destructive'>{error}</FieldDescription>}
        </Field>
    )
}

export default BarangayAccessField
