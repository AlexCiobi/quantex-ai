import { createCanvas } from 'canvas'
import { writeFileSync } from 'fs'

function generateIcon(size) {
  const canvas = createCanvas(size, size)
  const ctx = canvas.getContext('2d')

  // Background
  ctx.fillStyle = '#0A0B0E'
  ctx.fillRect(0, 0, size, size)

  // Rounded rect background for icon
  const pad = size * 0.15
  ctx.fillStyle = '#00C896'
  ctx.beginPath()
  ctx.roundRect(pad, pad, size - pad * 2, size - pad * 2, size * 0.2)
  ctx.fill()

  // "Q" letter
  ctx.fillStyle = '#0A0B0E'
  ctx.font = `bold ${size * 0.5}px Arial`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText('Q', size / 2, size / 2)

  return canvas.toBuffer('image/png')
}

writeFileSync('frontend/public/icon-192.png', generateIcon(192))
writeFileSync('frontend/public/icon-512.png', generateIcon(512))
console.log('Icons generated.')
