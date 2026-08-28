import {
  AppShell,
  Burger,
  Button,
  Drawer,
  Group,
  Stack,
  Text,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'

import {
  getUnreadTotal,
  MESSAGE_POLL_INTERVAL,
  unreadKey,
} from './api/messages'
import classes from './AppLayout.module.css'
import { useAuth } from './auth/useAuth'
import { NotificationBell } from './components/NotificationBell'
import { useNotificationToasts } from './lib/useNotificationToasts'

const NAV_ITEMS = [
  { to: '/analyze', label: 'Analyze' },
  { to: '/history', label: 'History' },
  { to: '/forum', label: 'Forum' },
  { to: '/messages', label: 'Messages' },
  { to: '/me', label: 'Account' },
]

function isActive(pathname: string, to: string): boolean {
  if (to === '/history') {
    return pathname.startsWith('/history') || pathname.startsWith('/analyses')
  }
  return pathname === to || pathname.startsWith(`${to}/`)
}

function NavItems({
  pathname,
  unreadCount,
  mobile = false,
  onNavigate,
}: {
  pathname: string
  unreadCount: number
  mobile?: boolean
  onNavigate?: () => void
}) {
  return (
    <>
      {NAV_ITEMS.map((item) => {
        const active = isActive(pathname, item.to)
        const className = mobile
          ? `${classes.mobileNavLink} ${active ? classes.mobileNavLinkActive : ''}`
          : `${classes.navLink} ${active ? classes.navLinkActive : ''}`
        return (
          <Link key={item.to} to={item.to} className={className} onClick={onNavigate}>
            <span>{item.label}</span>
            {item.to === '/messages' && unreadCount > 0 && (
              <span className={classes.unread}>{unreadCount}</span>
            )}
          </Link>
        )
      })}
    </>
  )
}

export function AppLayout() {
  const { email, logout } = useAuth()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [opened, { toggle, close }] = useDisclosure(false)
  const { data: unread } = useQuery({
    queryKey: unreadKey,
    queryFn: getUnreadTotal,
    refetchInterval: MESSAGE_POLL_INTERVAL,
  })
  const unreadCount = unread?.unread_count ?? 0
  useNotificationToasts()

  return (
    <AppShell header={{ height: 76 }} padding={0}>
      <AppShell.Header className={classes.header}>
        <div className={classes.headerInner}>
          <Link to="/analyze" className={classes.brand}>
            <span className={classes.brandMark}>CT</span>
            <span className={classes.brandName}>
              ClearTerms
              <small>read before you agree</small>
            </span>
          </Link>
          <nav className={classes.nav} aria-label="Main navigation">
            <NavItems pathname={pathname} unreadCount={unreadCount} />
          </nav>
          <Group gap="xs" className={classes.actions}>
            <NotificationBell />
            <Text className={classes.email} visibleFrom="sm">
              {email}
            </Text>
            <Button
              className={classes.logout}
              variant="subtle"
              color="ink"
              size="xs"
              onClick={() => {
                logout()
                navigate('/login')
              }}
            >
              Log out
            </Button>
            <Burger
              opened={opened}
              onClick={toggle}
              hiddenFrom="lg"
              size="sm"
              aria-label="Open navigation"
            />
          </Group>
        </div>
      </AppShell.Header>
      <Drawer opened={opened} onClose={close} title="Navigate" size="xs" padding="lg">
        <Stack gap={0}>
          <NavItems
            pathname={pathname}
            unreadCount={unreadCount}
            mobile
            onNavigate={close}
          />
        </Stack>
      </Drawer>
      <AppShell.Main>
        <main className={classes.main}>
          <Outlet />
        </main>
      </AppShell.Main>
    </AppShell>
  )
}
