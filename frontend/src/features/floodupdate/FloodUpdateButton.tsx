import { Droplets } from 'lucide-react'
import { Button } from '@/common/ui/button'

/** Starts flood-update placement; sits beside Point Evacuation. */
const FloodUpdateButton = ({ onClick }: { onClick: () => void }) => (
    <Button
        variant='ghost'
        className='h-9 cursor-pointer rounded-full bg-violet-100 text-violet-700 shadow-md hover:bg-violet-200 hover:text-violet-800'
        onClick={onClick}
    >
        <Droplets className='size-4' />
        Flood Update
    </Button>
)

export default FloodUpdateButton
