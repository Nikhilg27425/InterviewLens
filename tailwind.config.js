/** @type {import('tailwindcss').Config} */

// Every colour is a CSS variable (src/index.css), so light and dark mode share the same classes
const c = (name) => `rgb(var(--${name}) / <alpha-value>)`
const scale = (name, tones) => Object.fromEntries(
  Object.entries(tones).map(([step, tone]) => [step, c(`${name}-${tone}`)]))

const status = (name) => scale(name, {
  50: 'wash', 100: 'wash', 200: 'edge', 300: 'edge',
  400: 'text', 500: 'text', 600: 'text', 700: 'text', 800: 'text', 900: 'text',
})
const gray = scale('gray', { 50: 50, 100: 100, 200: 200, 300: 300, 400: 400, 500: 500, 600: 600, 700: 700, 800: 800, 900: 900 })
const link = {
  50: c('hover'), 100: c('mark'), 200: c('gray-200'), 300: c('gray-300'),
  400: c('link'), 500: c('link'), 600: c('link'), 700: c('link'), 800: c('link'), 900: c('ink'),
}
const amber = status('amber')
const green = status('green')

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ground: c('ground'), sheet: c('sheet'), ink: c('ink'), muted: c('muted'), mark: c('mark'),
        link: c('link'), risk: c('red-text'), slot: c('slot'), field: c('field'), hover: c('hover'),
        action: c('action'), 'on-action': c('on-action'),
        gray, blue: link, indigo: link, purple: link,
        red: status('red'), amber, orange: amber, yellow: amber, green, emerald: green,
      },
      // "White" is the page in one case and the text on a button in the other
      backgroundColor: { white: c('sheet'), blue: { ...link, 500: c('action'), 600: c('action'), 700: c('action-hover') } },
      textColor: { white: c('on-action') },
      fontFamily: {
        sans: ['"Geist Variable"', 'system-ui', 'sans-serif'],
        mono: ['"Geist Mono Variable"', 'ui-monospace', 'Consolas', 'monospace'],
      },
      fontSize: { xs: ['14px', '20px'], sm: ['15px', '22px'], base: ['16px', '24px'], lg: ['18px', '26px'], xl: ['21px', '29px'], '2xl': ['31px', '36px'] },
      fontWeight: { semibold: '550', bold: '620', extrabold: '620' },
      borderRadius: { md: '5px', lg: '7px', xl: '7px', '2xl': '4px' },
    },
  },
  plugins: [],
}
