import { QueryClient } from '@tanstack/react-query'

// Avoids refetch storms while keeping the console reasonably live.
export const queryClient = new QueryClient({
    defaultOptions: {
        queries: {
            // Don't pause on navigator.onLine === false: in-app browsers (Gmail's
            // custom tab / WebView) often report offline wrongly, which leaves
            // queries stuck in `pending` forever. Axios' own timeout/error handling
            // covers real outages.
            networkMode: 'always',
            staleTime: 60_000, // 1 min: risk snapshot changes on the pipeline cadence
            gcTime: 5 * 60_000,
            refetchOnWindowFocus: false,
            retry: 1,
        },
    },
})
