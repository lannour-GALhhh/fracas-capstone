import { ActivityIndicator, StyleSheet, View } from 'react-native'

import { radius, spacing, useTheme } from '@/common/theme'
import { Text } from '@/common/ui'

import { SUSCEPTIBILITY_COLORS, SUSCEPTIBILITY_LABELS, SUSCEPTIBILITY_ORDER } from '../constants/susceptibility'

interface Props {
    /** First download in progress (cached loads are near-instant). */
    loading: boolean
    /** No local copy and the download failed. */
    failed: boolean
}

/** Bottom-left key for the susceptibility layer, plus its load/failure state. */
export function SusceptibilityLegend({ loading, failed }: Props) {
    const theme = useTheme()
    return (
        <View
            style={[styles.card, { backgroundColor: theme.colors.bg, borderColor: theme.colors.border }]}
            pointerEvents="none"
        >
            <Text variant="label">Flood susceptibility</Text>
            {failed ? (
                <Text variant="caption" color="danger">
                    Couldn&apos;t load the map. Check your connection.
                </Text>
            ) : loading ? (
                <View style={styles.row}>
                    <ActivityIndicator size="small" color={theme.colors.primary} />
                    <Text variant="caption" color="textMuted">
                        Downloading (first time only)…
                    </Text>
                </View>
            ) : (
                [...SUSCEPTIBILITY_ORDER].reverse().map((level) => (
                    <View key={level} style={styles.row}>
                        <View style={[styles.swatch, { backgroundColor: SUSCEPTIBILITY_COLORS[level] }]} />
                        <Text variant="caption">{SUSCEPTIBILITY_LABELS[level]}</Text>
                    </View>
                ))
            )}
        </View>
    )
}

const styles = StyleSheet.create({
    // Mirrors MapControls on the opposite side, just above the collapsed sheet.
    card: {
        position: 'absolute',
        left: spacing.lg,
        bottom: '20%',
        marginBottom: spacing.md,
        maxWidth: 200,
        padding: spacing.md,
        gap: spacing.xs,
        borderRadius: radius.md,
        borderWidth: StyleSheet.hairlineWidth,
        elevation: 4,
        shadowColor: '#000',
        shadowOpacity: 0.2,
        shadowRadius: 6,
        shadowOffset: { width: 0, height: 2 },
    },
    row: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
    swatch: { width: 14, height: 14, borderRadius: 3 },
})
