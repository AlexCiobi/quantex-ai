/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    screens: {
      sm: '640px',
      md: '768px',
      lg: '1024px',
      xl: '1280px',
    },
    extend: {
      colors: {
        bg: '#04020f',
        surface: '#0d0821',
        'surface-2': '#160d30',
        'surface-3': '#1e1040',
        accent: '#a78bfa',
        'accent-hover': '#9370f0',
        'accent-dim': 'rgba(167,139,250,0.12)',
        'accent-purple': '#7c3aed',
        'accent-pink': '#f472b6',
        'accent-violet': '#a78bfa',
        'accent-green': '#34d399',
        'accent-red': '#f87171',
        bull: '#38bdf8',
        bear: '#f87171',
        warn: '#F59E0B',
        'text-primary': '#f8fafc',
        'text-secondary': '#c4b5fd',
        'text-muted': '#6b7280',
        border: 'rgba(167,139,250,0.15)',
        'border-hover': 'rgba(167,139,250,0.35)',
        'border-active': 'rgba(167,139,250,0.5)',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      borderRadius: {
        DEFAULT: '8px',
        lg: '8px',
        xl: '12px',
      },
      fontSize: {
        metric: ['28px', '1.1'],
        'metric-sm': ['20px', '1.1'],
      },
      backdropBlur: {
        xs: '4px',
      },
    },
  },
  plugins: [],
}
