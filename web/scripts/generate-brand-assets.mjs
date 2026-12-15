import { readFile, writeFile } from 'node:fs/promises'
import { chromium } from 'playwright'

const publicDir = new URL('../public/', import.meta.url)
const source = await readFile(new URL('logo.svg', publicDir))
const svg = `data:image/svg+xml;base64,${source.toString('base64')}`
const faviconSizes = [16, 32, 48]
const pngFiles = [
  ['apple-touch-icon.png', 180],
  ['logo-256.png', 256],
]

const browser = await chromium.launch({ channel: process.argv[2] })
try {
  const page = await browser.newPage()
  const sizes = [...faviconSizes, ...pngFiles.map(([, size]) => size)]
  const dataUrls = await page.evaluate(async ({ svg, sizes }) => {
    const logo = new Image()
    logo.src = svg
    await logo.decode()
    return sizes.map(size => {
      const canvas = document.createElement('canvas')
      canvas.width = size
      canvas.height = size
      canvas.getContext('2d').drawImage(logo, 0, 0, size, size)
      return canvas.toDataURL('image/png')
    })
  }, { svg, sizes })
  const pngs = dataUrls.map(url => Buffer.from(url.split(',')[1], 'base64'))
  const iconFrames = pngs.slice(0, faviconSizes.length)

  // The ICO directory points to one alpha-preserving PNG per favicon size.
  const directory = Buffer.alloc(6 + 16 * iconFrames.length)
  directory.writeUInt16LE(1, 2)
  directory.writeUInt16LE(iconFrames.length, 4)
  let offset = directory.length
  for (const [index, png] of iconFrames.entries()) {
    const entry = 6 + 16 * index
    directory[entry] = faviconSizes[index]
    directory[entry + 1] = faviconSizes[index]
    directory.writeUInt16LE(1, entry + 4)
    directory.writeUInt16LE(32, entry + 6)
    directory.writeUInt32LE(png.length, entry + 8)
    directory.writeUInt32LE(offset, entry + 12)
    offset += png.length
  }

  await Promise.all([
    writeFile(new URL('favicon.svg', publicDir), source),
    writeFile(new URL('favicon.ico', publicDir), Buffer.concat([directory, ...iconFrames])),
    ...pngFiles.map(([name], index) =>
      writeFile(new URL(name, publicDir), pngs[iconFrames.length + index])),
  ])
} finally {
  await browser.close()
}
