import { Group, Title } from '@mantine/core'
import type { ReactNode } from 'react'

import classes from './PageHeader.module.css'

interface Props {
  title: string
  description?: string
  action?: ReactNode
}

export function PageHeader({ title, description, action }: Props) {
  return (
    <div className={classes.root}>
      <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
        <div>
          <Title order={1}>{title}</Title>
        </div>
        {action}
      </Group>
      {description && <p className={classes.description}>{description}</p>}
    </div>
  )
}
