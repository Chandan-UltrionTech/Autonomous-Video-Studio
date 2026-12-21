import fs from 'node:fs';
import { createHash } from 'node:crypto';
import http from 'node:http';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { pathToFileURL } from 'node:url';

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i += 2) {
    const key = argv[i].replace(/^--/, '');
    args[key] = argv[i + 1];
  }
  return args;
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.wav': 'audio/wav',
  '.mp3': 'audio/mpeg',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf',
};

function startStaticServer(rootDir, reads) {
  const root = path.resolve(rootDir);
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const reqPath = decodeURIComponent((req.url || '/').split('?')[0]);
        const rel = reqPath === '/' ? 'index.html' : reqPath.replace(/^\/+/, '');
        const resolved = path.resolve(root, rel);
        if (resolved !== root && !resolved.startsWith(root + path.sep)) {
          res.writeHead(403);
          res.end('Forbidden');
          return;
        }
        if (!fs.existsSync(resolved) || fs.statSync(resolved).isDirectory()) {
          res.writeHead(404);
          res.end('Not found');
          return;
        }
        const ext = path.extname(resolved).toLowerCase();
        res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
        const stream = fs.createReadStream(resolved);
        const hash = createHash('sha256');
        let bytes = 0;
        stream.on('data', (chunk) => { bytes += chunk.length; hash.update(chunk); });
        stream.on('error', () => res.destroy());
        res.once('finish', () => {
          if (stream.readableEnded && bytes > 0 && reads.size < 1024) {
            reads.add(hash.digest('hex'));
          }
        });
        stream.pipe(res);
      } catch {
        res.writeHead(500);
        res.end('Internal error');
      }
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, port: addr.port });
    });
  });
}

async function launchBrowser(chromium) {
  const baseArgs = ['--disable-dev-shm-usage', '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'];
  try {
    return await chromium.launch({ headless: true, chromiumSandbox: true, args: baseArgs });
  } catch (error) {
    if (process.env.STUDIO_PACKAGED_CHROMIUM === '1') throw error;
    const localApp = process.env.LOCALAPPDATA;
    if (localApp) {
      const pwDir = path.join(localApp, 'ms-playwright');
      if (fs.existsSync(pwDir)) {
        const dirs = fs.readdirSync(pwDir).filter((d) => d.startsWith('chromium_headless_shell-')).sort().reverse();
        for (const d of dirs) {
          const exe = path.join(pwDir, d, 'chrome-headless-shell-win64', 'chrome-headless-shell.exe');
          if (fs.existsSync(exe)) {
            return await chromium.launch({ headless: true, chromiumSandbox: true, executablePath: exe, args: baseArgs });
          }
        }
      }
    }
    for (const channel of ['msedge', 'chrome']) {
      try {
        return await chromium.launch({ headless: true, chromiumSandbox: true, channel, args: baseArgs });
      } catch {
        // try next browser channel
      }
    }
    throw new Error('No Chromium, Edge, or Chrome executable available for web_canvas rendering.');
  }
}

async function main() {
  const args = parseArgs(process.argv);
  const projectDir = path.resolve(args['project-dir']);
  const entry = (args.entry || 'index.html').replace(/^\/+/, '');
  const outVideo = path.resolve(args['out-video']);
  const outThumb = path.resolve(args['out-thumb']);
  const outLog = path.resolve(args['out-log']);
  const width = Number(args.width || 720);
  const height = Number(args.height || 1280);
  const fps = Number(args.fps || 24);
  const duration = Number(args.duration || 30);
  const crf = Number(args.crf || 22);
  const preset = args.preset || 'veryfast';
  const concurrency = Number(args.concurrency || 2);
  const audioPath = args.audio ? path.resolve(args.audio) : null;
  const playwrightEntry = path.resolve(args['playwright-entry']);

  const { chromium } = await import(pathToFileURL(playwrightEntry).href);
  const totalFrames = Math.max(1, Math.round(duration * fps));
  const thumbFrame = Math.min(Math.max(1, Math.floor(fps / 2)), totalFrames - 1);
  const logs = [];
  const note = (line) => {
    if (logs.length < 128) logs.push(line.slice(0, 512));
  };

  const reads = new Set();
  const { server, port } = await startStaticServer(projectDir, reads);
  const allowedOrigin = `http://127.0.0.1:${port}`;
  let browser;
  let ffmpeg;

  try {
    browser = await launchBrowser(chromium);
    const context = await browser.newContext({
      viewport: { width, height },
      deviceScaleFactor: 1,
      offline: false,
      serviceWorkers: 'block',
    });
    const page = await context.newPage();

    // Strict egress isolation: untrusted project code cannot reach external URLs or local host ports.
    await context.routeWebSocket('**/*', ws => ws.close());
    await context.route('**/*', (route) => {
      try {
        const parsed = new URL(route.request().url());
        if (parsed.origin === allowedOrigin || parsed.protocol === 'data:' || parsed.protocol === 'blob:') {
          return route.continue();
        }
      } catch {
        // Block malformed URLs
      }
      note(`BLOCKED_REQUEST: ${route.request().url().split(/[?#]/, 1)[0]}`);
      return route.abort('blockedbyclient');
    });

    page.on('console', (msg) => {
      if (msg.type() === 'error' || msg.type() === 'warning') {
        note(`CONSOLE_${msg.type().toUpperCase()}: ${msg.text()}`);
      }
    });
    page.on('pageerror', (err) => {
      note(`PAGEERROR: ${err.stack || err.message}`);
    });

    await page.goto(`${allowedOrigin}/${entry}`, { waitUntil: 'domcontentloaded', timeout: 30_000 });
    await page.evaluate(async () => {
      if (document.fonts && document.fonts.ready) {
        await document.fonts.ready;
      }
    });
    await page.waitForFunction(
      () => window.__AVS_READY__ === true || typeof window.__AVS_RENDER_FRAME__ === 'function' || typeof window.renderFrame === 'function',
      null,
      { timeout: 15_000 },
    );

    const hasHook = await page.evaluate(
      () => typeof window.__AVS_RENDER_FRAME__ === 'function' || typeof window.renderFrame === 'function',
    );
    if (!hasHook) {
      throw new Error('Generated project must define window.__AVS_RENDER_FRAME__(frame, time, duration, width, height).');
    }

    const ffArgs = [
      '-nostdin',
      '-hide_banner',
      '-v',
      'error',
      '-y',
      '-f',
      'image2pipe',
      '-vcodec',
      'png',
      '-r',
      String(fps),
      '-i',
      'pipe:0',
    ];
    if (audioPath && fs.existsSync(audioPath)) {
      ffArgs.push(
        '-protocol_whitelist',
        'file',
        '-i',
        audioPath,
        '-map',
        '0:v:0',
        '-map',
        '1:a:0',
        '-c:a',
        'aac',
        '-b:a',
        '160k',
      );
    }
    ffArgs.push(
      '-filter_threads',
      String(concurrency),
      '-vf',
      `scale=${width}:${height}:flags=lanczos`,
      '-threads',
      String(concurrency),
      '-c:v',
      'libx264',
      '-preset',
      preset,
      '-crf',
      String(crf),
      '-pix_fmt',
      'yuv420p',
      '-t',
      (totalFrames / fps).toFixed(6),
      '-movflags',
      '+faststart',
      outVideo,
    );

    ffmpeg = spawn('ffmpeg', ffArgs, { stdio: ['pipe', 'ignore', 'pipe'] });
    const ffErr = [];
    ffmpeg.stderr.on('data', (chunk) => ffErr.push(chunk.toString('utf8')));
    const ffDone = new Promise((res, rej) => {
      ffmpeg.on('error', rej);
      ffmpeg.on('close', (code) => {
        if (code === 0) res();
        else rej(new Error(`FFmpeg exited ${code}: ${ffErr.join('')}`));
      });
    });

    process.stdout.write(`AVS_PROGRESS 0 ${totalFrames}\n`);
    for (let frame = 0; frame < totalFrames; frame += 1) {
      const timeSeconds = frame / fps;
      await page.evaluate(
        async ({ f, t, d, w, h }) => {
          const fn = window.__AVS_RENDER_FRAME__ || window.renderFrame;
          await fn(f, t, d, w, h);
        },
        { f: frame, t: timeSeconds, d: duration, w: width, h: height },
      );
      const pngBuffer = await page.screenshot({ type: 'png', animations: 'allow' });
      if (frame === thumbFrame) {
        fs.writeFileSync(outThumb, await page.screenshot({ type: 'jpeg', quality: 86, animations: 'allow' }));
      }
      if (!ffmpeg.stdin.write(pngBuffer)) {
        await new Promise((res) => ffmpeg.stdin.once('drain', res));
      }
      if ((frame + 1) % fps === 0 || frame + 1 === totalFrames) {
        process.stdout.write(`AVS_PROGRESS ${frame + 1} ${totalFrames}\n`);
      }
    }
    ffmpeg.stdin.end();
    await ffDone;
    fs.writeFileSync(path.join(path.dirname(outLog), 'render-reads.json'),
      JSON.stringify({ version: 1, sha256: [...reads].sort() }), { flag: 'wx' });
    logs.push(`RENDER_COMPLETE: ${totalFrames} frames at ${width}x${height} ${fps}fps`);
  } finally {
    fs.writeFileSync(outLog, logs.join('\n') + '\n', 'utf8');
    if (browser) await browser.close().catch(() => {});
    server.close();
  }
}

main().catch((err) => {
  process.stderr.write((err && err.stack ? err.stack : String(err)) + '\n');
  process.exit(1);
});
