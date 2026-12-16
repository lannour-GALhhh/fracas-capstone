import { Siren } from 'lucide-react'
import { Button } from '@/common/ui/button'
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/common/ui/dialog'

interface Props {
    open: boolean
    /** What is about to be evacuated, e.g. "Tetuan" or "3 barangays". */
    target: string
    pending?: boolean
    onOpenChange: (open: boolean) => void
    onConfirm: () => void
}

/** Final "are you sure?" gate shown before ANY evacuation is declared. */
const ConfirmDeclareDialog = ({ open, target, pending = false, onOpenChange, onConfirm }: Props) => (
    <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className='sm:max-w-sm'>
            <DialogHeader>
                <DialogTitle className='text-destructive flex items-center gap-2'>
                    <Siren className='size-4' />
                    Final confirmation
                </DialogTitle>
                <DialogDescription>
                    You are about to declare an evacuation for <strong>{target}</strong>. Affected
                    residents will be alerted immediately. Continue?
                </DialogDescription>
            </DialogHeader>
            <DialogFooter>
                <Button
                    type='button'
                    variant='outline'
                    disabled={pending}
                    onClick={() => onOpenChange(false)}
                >
                    Go back
                </Button>
                <Button
                    type='button'
                    variant='destructive'
                    className='cursor-pointer'
                    disabled={pending}
                    onClick={onConfirm}
                >
                    <Siren className='size-4' />
                    {pending ? 'Declaring…' : 'Yes, declare evacuation'}
                </Button>
            </DialogFooter>
        </DialogContent>
    </Dialog>
)

export default ConfirmDeclareDialog
