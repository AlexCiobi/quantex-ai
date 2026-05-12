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
        bg: '#0A0B0E',
        surface: '#111318',
        'surface-2': '#1A1D24',
        'surface-3': '#22252E',
        accent: '#00C896',
        'accent-hover': '#00B085',
        'accent-dim': 'rgba(0,200,150,0.1)',
        bull: '#00C896',
        bear: '#FF4560',
        warn: '#F59E0B',
        'text-primary': '#FFFFFF',
        'text-secondary': '#8B92A5',
        'text-muted': '#4B5563',
        border: 'rgba(255,255,255,0.07)',
        'border-hover': 'rgba(255,255,255,0.15)',
        'border-active': 'rgba(0,200,150,0.4)',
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
    },
  },
  plugins: [],
}
