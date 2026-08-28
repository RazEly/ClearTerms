import {
  Button,
  Card,
  createTheme,
  Input,
  InputWrapper,
  Paper,
  PasswordInput,
  Slider,
  Textarea,
  TextInput,
  type MantineColorsTuple,
} from '@mantine/core'

// "Redline" design system — contract-markup vernacular: ink on paper,
// redline red for flagged clauses, highlighter yellow for margin notes,
// green for clean clauses. Anchors live in `other` for CSS-module use.

const redline: MantineColorsTuple = [
  '#FCF0F0',
  '#F6DCDC',
  '#EBBABB',
  '#E09495',
  '#D66F72',
  '#C75F5A',
  '#AF4744', // anchor
  '#923B39',
  '#783131',
  '#5E2728',
]

const ink: MantineColorsTuple = [
  '#F2F4F7',
  '#E4E7EC',
  '#CBD1DA',
  '#AFB8C6',
  '#96A2B4',
  '#8492A6',
  '#647486',
  '#4A596A',
  '#303E4D',
  '#172536', // anchor
]

const ok: MantineColorsTuple = [
  '#EBF6F1',
  '#D6EBE0',
  '#ADD8C3',
  '#81C4A4',
  '#5DB48A',
  '#3E9874',
  '#28765A', // anchor
  '#21644C',
  '#1B523F',
  '#153F31',
]

const highlight: MantineColorsTuple = [
  '#FEFAEA',
  '#FCF3CD',
  '#F9EAA4',
  '#F7E077',
  '#F6DA57',
  '#E8CF57', // anchor
  '#CDB244',
  '#AF9536',
  '#8F792D',
  '#6F5F24',
]

// Quiet, filled fields keep the focus on the agreement rather than the form
// chrome. The analysis paste surface has its own more editorial treatment.
const field = {
  input: {
    backgroundColor: '#F7F9FC',
    border: '1px solid #D8E1EC',
    borderRadius: 10,
    paddingLeft: 12,
    paddingRight: 12,
  },
}

export const theme = createTheme({
  white: '#FCFCF9',
  black: '#172536',
  colors: { redline, ink, ok, highlight },
  // Actions use the dependable blue-black of a case file. Red is reserved for
  // clauses that need attention, rather than competing with every button.
  primaryColor: 'ink',
  primaryShade: 9,
  fontFamily: '"Source Sans 3", system-ui, sans-serif',
  fontFamilyMonospace: 'ui-monospace, "SF Mono", Menlo, Consolas, monospace',
  headings: {
    fontFamily: '"Source Serif 4", Georgia, serif',
    fontWeight: '600',
    sizes: {
      h1: { fontSize: '2.4rem', lineHeight: '1.1', fontWeight: '600' },
      h2: { fontSize: '1.9rem', lineHeight: '1.15', fontWeight: '600' },
      h3: { fontSize: '1.4rem', lineHeight: '1.2', fontWeight: '600' },
      h4: { fontSize: '1.1rem', lineHeight: '1.25', fontWeight: '600' },
    },
  },
  defaultRadius: 'md',
  other: {
    paper: '#FCFCF9',
    ink: '#172536',
    redline: '#AF4744',
    highlight: '#E8CF57',
    ok: '#28765A',
    // Hairline rule tint used across document surfaces.
    rule: 'var(--mantine-color-ink-2)',
  },
  components: {
    Paper: Paper.extend({
      defaultProps: { shadow: undefined },
      styles: {
        root: {
          borderColor: 'var(--mantine-color-ink-2)',
          backgroundColor: 'var(--mantine-color-white)',
          borderRadius: 14,
          boxShadow: '0 10px 24px rgba(23, 37, 54, 0.035)',
        },
      },
    }),
    Card: Card.extend({
      styles: {
        root: {
          borderColor: 'var(--mantine-color-ink-2)',
          backgroundColor: 'var(--mantine-color-white)',
          borderRadius: 14,
          boxShadow: '0 10px 24px rgba(23, 37, 54, 0.035)',
        },
      },
    }),
    Button: Button.extend({
      defaultProps: { radius: 'md' },
      styles: {
        root: { minHeight: 38, paddingInline: 16 },
        label: { fontWeight: 600, letterSpacing: '0.015em' },
      },
    }),
    TextInput: TextInput.extend({ styles: field }),
    PasswordInput: PasswordInput.extend({ styles: field }),
    Textarea: Textarea.extend({ styles: field }),
    Input: Input.extend({
      styles: {
        input: { '::placeholder': { color: 'var(--mantine-color-ink-4)' } },
      },
    }),
    // Labels read as filing captions: small, uppercase, letterspaced mono.
    InputWrapper: InputWrapper.extend({
      styles: {
        label: {
          fontFamily: 'var(--mantine-font-family-monospace)',
          fontSize: '0.7rem',
          textTransform: 'uppercase',
          letterSpacing: '0.08em',
          color: 'var(--mantine-color-ink-6)',
          marginBottom: 6,
        },
        description: { color: 'var(--mantine-color-ink-5)' },
      },
    }),
    // The redline treatment the plan called for: a red bar advancing over an
    // ink track, with a squared, ink-bordered thumb like a redaction marker.
    Slider: Slider.extend({
      defaultProps: { color: 'redline' },
      styles: {
        track: { backgroundColor: 'var(--mantine-color-ink-1)' },
        bar: { backgroundColor: 'var(--mantine-color-redline-6)' },
        thumb: {
          borderRadius: 1,
          border: '2px solid var(--mantine-color-ink-9)',
          backgroundColor: 'var(--mantine-color-redline-6)',
          width: 16,
          height: 16,
        },
        markLabel: {
          fontFamily: 'var(--mantine-font-family-monospace)',
          fontSize: '0.65rem',
          textTransform: 'uppercase',
          letterSpacing: '0.06em',
          color: 'var(--mantine-color-ink-5)',
        },
        mark: { borderColor: 'var(--mantine-color-ink-3)' },
      },
    }),
  },
})
