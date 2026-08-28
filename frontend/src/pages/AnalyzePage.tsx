import {
    Alert,
    Box,
    Button,
    Center,
    Group,
    Loader,
    Paper,
    Text,
    Textarea,
    TextInput,
} from '@mantine/core'
import { useForm } from '@mantine/form'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { analyze, getAnalysis } from '../api/analysis'
import { isNotReady } from '../api/client'
import type { VerdictResponse } from '../api/types'
import { AnalysisReport } from '../components/AnalysisReport'
import { BackendNotReady } from '../components/BackendNotReady'
import { CharCount } from '../components/CharCount'
import { PageHeader } from '../components/PageHeader'
import { VerdictStamp } from '../components/VerdictStamp'
import { MAX_ANALYZE_CHARS, MAX_URL_CHARS } from '../lib/limits'
import classes from './AnalyzePage.module.css'

export function AnalyzePage() {
    const queryClient = useQueryClient()
    const [result, setResult] = useState<VerdictResponse | null>(null)
    // Characters the last edit tried to add past the cap. Recomputed on every
    // change, so it clears itself as soon as the user types again.
    const [dropped, setDropped] = useState(0)

    const form = useForm({
        initialValues: { text: '', url: '' },
        validate: {
            // Length is enforced by clipping in the textarea's onChange below, so
            // emptiness is all that is left to validate here.
            text: (v) => (v.trim().length === 0 ? 'Paste the terms to analyze' : null),
            url: (v) => {
                if (!v.trim()) return null
                try {
                    new URL(v.trim())
                    return null
                } catch {
                    return 'Enter a full URL, or leave this empty'
                }
            },
        },
    })

    const mutation = useMutation({
        // Keyed so HistoryPage can observe the in-flight analysis via
        // useMutationState and render a pending row while it runs.
        mutationKey: ['analyze'],
        mutationFn: analyze,
        onSuccess: (res) => {
            setResult(res)
            // The backend appends a history entry for every analysis.
            queryClient.invalidateQueries({ queryKey: ['history'] })
        },
        onError: (err) => {
            if (!isNotReady(err)) {
                notifications.show({ color: 'red', message: err.message })
            }
        },
    })

    const analysisId = result?.analysis_id
    const detailQuery = useQuery({
        queryKey: ['analysis', analysisId],
        queryFn: () => getAnalysis(analysisId as number),
        enabled: analysisId != null,
    })

    const handleSubmit = form.onSubmit(({ text, url }) => {
        setResult(null)
        mutation.mutate({ text: text.trim(), url: url.trim() || null })
    })

    return (
        <Box>
            <PageHeader
                title="Know what you’re agreeing to."
                description="Drop in an agreement and get a plain-language read on the clauses that deserve your attention."
            />
            <form onSubmit={handleSubmit} className={classes.form}>
                <div className={classes.workbench}>
                    <section className={classes.documentPanel}>
                        <div className={classes.panelIntro}>
                            <div>
                                <h2>Paste the agreement</h2>
                            </div>
                        </div>
                        <Textarea
                            label="Terms of service text"
                            placeholder="Paste the full terms here…"
                            autosize
                            minRows={12}
                            maxRows={22}
                            disabled={mutation.isPending}
                            classNames={{ input: classes.pasteArea }}
                            {...form.getInputProps('text')}
                            // Clipped here rather than with maxLength: the browser applies
                            // maxLength before React sees the paste, so the overflow becomes
                            // unmeasurable — i.e. silent — and a quietly truncated document
                            // yields a confident verdict on terms the user never submitted.
                            // Clipping in onChange caps the value the same way but keeps the
                            // dropped count, which the alert below reports.
                            onChange={(e) => {
                                const next = e.currentTarget.value
                                const clipped = next.slice(0, MAX_ANALYZE_CHARS)
                                setDropped(next.length - clipped.length)
                                form.setFieldValue('text', clipped)
                            }}
                        />
                        <CharCount value={form.values.text} max={MAX_ANALYZE_CHARS} showFrom={0} />
                        {dropped > 0 && (
                            <Alert color="yellow" mt="sm">
                                Cut {dropped.toLocaleString()} characters at the{' '}
                                {MAX_ANALYZE_CHARS.toLocaleString()}-character limit. Only the text above will
                                be analyzed.
                            </Alert>
                        )}
                        <div className={classes.sourceField}>
                            <TextInput
                                label="Source URL"
                                description="Optional — where this agreement came from"
                                placeholder="https://example.com/terms"
                                ff="monospace"
                                maxLength={MAX_URL_CHARS}
                                disabled={mutation.isPending}
                                {...form.getInputProps('url')}
                            />
                        </div>
                        <Group justify="space-between" className={classes.submitRow}>
                            <span className={classes.statusLine}>
                                {mutation.isPending ? 'Reading the document…' : ''}
                            </span>
                            {/* Left enabled on purpose: submitting is how an empty box gets its
                  validation message. A disabled button would explain nothing. */}
                            <Button type="submit" loading={mutation.isPending}>
                                Analyze terms
                            </Button>
                        </Group>
                    </section>
                </div>
            </form>

            {mutation.error && isNotReady(mutation.error) && (
                <BackendNotReady feature="Analysis" />
            )}

            {result && (
                <Paper withBorder p="lg" mt="xl" className={classes.resultPanel}>
                    <Center mb="lg">
                        <VerdictStamp verdict={result.verdict} size="lg" />
                    </Center>
                    {detailQuery.isPending && (
                        <Group justify="center" gap="xs" py="md">
                            <Loader size="sm" />
                            <Text size="sm" c="ink.6">
                                Preparing the clause breakdown…
                            </Text>
                        </Group>
                    )}
                    {detailQuery.error &&
                        (isNotReady(detailQuery.error) ? (
                            <Text size="sm" c="ink.6" ta="center" py="md">
                                Clause breakdown isn&apos;t available yet.
                            </Text>
                        ) : (
                            <Alert color="red" mt="md">
                                Failed to load the clause breakdown: {detailQuery.error.message}
                            </Alert>
                        ))}
                    {detailQuery.data && (
                        <Box mt="md">
                            <AnalysisReport detail={detailQuery.data} />
                        </Box>
                    )}
                </Paper>
            )}
        </Box>
    )
}
