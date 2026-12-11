import { spawn } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const appDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const rootDir = path.resolve(appDir, '..')
const envFile = path.join(rootDir, '.env')
const env = { ...process.env }

if (fs.existsSync(envFile)) {
  for (const line of fs.readFileSync(envFile, 'utf8').split(/\r?\n/)) {
    const match = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$/)
    if (!match || line.trim().startsWith('#')) continue
    const key = match[1]
    let value = match[2]
    if ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'"))) value = value.slice(1, -1)
    if (env[key] === undefined) env[key] = value
  }
}

const python = path.join(rootDir, '.venv', 'Scripts', 'python.exe')
const vite = path.join(appDir, 'node_modules', 'vite', 'bin', 'vite.js')
let backend = null
try {
  const response = await fetch('http://127.0.0.1:8000/api/health', { signal: AbortSignal.timeout(1500) })
  if (!response.ok) throw new Error('backend unavailable')
} catch {
  backend = spawn(python, ['-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', '8000'], { cwd: rootDir, env, stdio: 'inherit' })
}
const frontend = spawn(process.execPath, [vite, ...process.argv.slice(2)], { cwd: appDir, env, stdio: 'inherit' })
let closing = false

function shutdown(code = 0) {
  if (closing) return
  closing = true
  backend?.kill()
  frontend.kill()
  setTimeout(() => process.exit(code), 300).unref()
}

backend?.on('exit', (code) => { if (!closing && code) shutdown(code) })
frontend.on('exit', (code) => shutdown(code || 0))
process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
