import { useState } from 'react'
import { BrowserRouter, Routes, Route, NavLink } from 'react-router-dom'
import {
  LayoutDashboard, Activity, BarChart2,
  History, Settings as SettingsIcon, Menu, X,
} from 'lucide-react'
import clsx from 'clsx'
import TopBar from './components/TopBar'
import InstallPrompt from './components/InstallPrompt'
import ProtectedRoute from './components/ProtectedRoute'
import { AuthProvider } from './contexts/AuthContext'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import SignupPage from './pages/SignupPage'
import AuthCallback from './pages/AuthCallback'
import NoSubscriptionPage from './pages/NoSubscriptionPage'
import Dashboard from './pages/Dashboard'
import LiveAnalysis from './pages/LiveAnalysis'
import Backtesting from './pages/Backtesting'
import SignalHistory from './pages/SignalHistory'
import BrokerManagement from './pages/BrokerManagement'
import Settings from './pages/Settings'
import { useWebSocket } from './hooks/useWebSocket'

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: false },
  { to: '/live',      label: 'Live',      icon: Activity,          end: false },
  { to: '/backtest',  label: 'Backtest',  icon: BarChart2,         end: false },
  { to: '/signals',   label: 'Signals',   icon: History,           end: false },
  { to: '/settings',  label: 'Settings',  icon: SettingsIcon,      end: false },
]

function AppInner() {
  useWebSocket()
  const [sidebarExpanded, setSidebarExpanded] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)

  return (
    <div className="flex flex-col h-screen overflow-hidden bg-bg">
      {/* Tablet hamburger bar */}
      <div className="hidden md:flex lg:hidden items-center h-[44px] bg-surface border-b border-border px-4 shrink-0">
        <button
          onClick={() => setMobileMenuOpen(o => !o)}
          className="text-text-secondary hover:text-text-primary p-1"
        >
          {mobileMenuOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
        <span className="ml-3 font-semibold text-[14px] text-text-primary tracking-wide">Quantex AI</span>
      </div>

      {/* Tablet slide-out */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        >
          <nav
            className="w-[220px] h-full bg-surface border-r border-border py-3 flex flex-col gap-0.5"
            onClick={e => e.stopPropagation()}
          >
            {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={() => setMobileMenuOpen(false)}
                className={({ isActive }) => clsx(
                  'flex items-center gap-3 h-10 px-4 transition-all duration-150 relative',
                  isActive ? 'text-accent bg-accent-dim' : 'text-text-secondary hover:text-text-primary hover:bg-surface-2',
                )}
              >
                {({ isActive }) => (
                  <>
                    {isActive && <div className="absolute left-0 top-1 bottom-1 w-[2px] bg-accent rounded-r" />}
                    <Icon size={18} className="shrink-0" />
                    <span className="text-[13px] font-medium whitespace-nowrap">{label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </nav>
        </div>
      )}

      <TopBar />

      <div className="flex flex-1 overflow-hidden">
        {/* Desktop sidebar */}
        <nav
          className={clsx(
            'hidden lg:flex bg-surface border-r border-border flex-col py-3 gap-0.5 shrink-0 transition-all duration-150 overflow-hidden',
            sidebarExpanded ? 'w-[220px]' : 'w-[56px]',
          )}
          onMouseEnter={() => setSidebarExpanded(true)}
          onMouseLeave={() => setSidebarExpanded(false)}
        >
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              title={!sidebarExpanded ? label : undefined}
              className={({ isActive }) => clsx(
                'flex items-center gap-3 h-10 px-4 transition-all duration-150 relative',
                isActive ? 'text-accent bg-accent-dim' : 'text-text-secondary hover:text-text-primary hover:bg-surface-2',
              )}
            >
              {({ isActive }) => (
                <>
                  {isActive && <div className="absolute left-0 top-1 bottom-1 w-[2px] bg-accent rounded-r" />}
                  <Icon size={18} className="shrink-0" />
                  {sidebarExpanded && <span className="text-[13px] font-medium whitespace-nowrap">{label}</span>}
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {/* Main content */}
        <main className="flex-1 overflow-hidden main-content">
          <Routes>
            <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
            <Route path="/live"      element={<ProtectedRoute><LiveAnalysis /></ProtectedRoute>} />
            <Route path="/backtest"  element={<ProtectedRoute><Backtesting /></ProtectedRoute>} />
            <Route path="/signals"   element={<ProtectedRoute><SignalHistory /></ProtectedRoute>} />
            <Route path="/brokers"   element={<ProtectedRoute><BrokerManagement /></ProtectedRoute>} />
            <Route path="/settings"  element={<ProtectedRoute><Settings /></ProtectedRoute>} />
          </Routes>
        </main>
      </div>

      {/* Mobile bottom nav */}
      <nav className="mobile-bottom-nav md:hidden">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) => clsx(isActive && 'active')}
          >
            <Icon size={20} />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Public routes */}
          <Route path="/"                element={<LandingPage />} />
          <Route path="/login"           element={<LoginPage />} />
          <Route path="/signup"          element={<SignupPage />} />
          <Route path="/auth/callback"   element={<AuthCallback />} />
          <Route path="/no-subscription" element={<NoSubscriptionPage />} />
          {/* Protected app shell */}
          <Route path="/*" element={<AppInner />} />
        </Routes>
        <InstallPrompt />
      </AuthProvider>
    </BrowserRouter>
  )
}
