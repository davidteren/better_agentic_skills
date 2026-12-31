// Save <name>.html as docs/<name>.mp4 with its poster docs/<name>.jpg. It needs Node 22 or later, Google Chrome and ffmpeg. No packages.
// On Linux, name the browser: CHROME=/path/to/chromium node tools/film/render.mjs setup.
// New sound: SOUND=<folder>/inside.wav node tools/film/render.mjs inside (sound.py makes that file). Without SOUND, a film keeps the sound that it has.
// The film: node tools/film/render.mjs run        Single frames, to look at: node tools/film/render.mjs run <folder> 2 14 40
import { spawn } from 'node:child_process';
import { copyFileSync, existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = fileURLToPath(new URL('.', import.meta.url)), DOCS = join(HERE, '../../docs'), FPS = 50, TABS = 8, POSTER = { run: 39.6, inside: 64.5, setup: 13.5, folder: 29.4, work: 28 };
const PICTURE = ['-preset', 'slow', '-tune', 'animation', '-crf', '20', '-g', '250'], VOICE = process.platform === 'darwin' ? ['-c:a', 'aac_at', '-b:a', '160k'] : ['-c:a', 'aac', '-b:a', '224k'];   // the encoder of macOS sounds better, so the other one gets more data
const COLOUR = ['-vf', 'scale=out_range=tv:out_color_matrix=bt709,format=yuv420p', '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709'];   // the normal colours of HD video, so yellow stays the same yellow
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const ROOT_USER = process.getuid?.() === 0 ? ['--no-sandbox'] : [];   // Chrome does not start as root (a cloud container) with its sandbox
const [film, folder, ...times] = process.argv.slice(2);
if (!film || !existsSync(join(HERE, film + '.html'))) { console.error('Name a film: node tools/film/render.mjs run'); process.exit(1); }

const profile = mkdtempSync(join(tmpdir(), 'film-'));
const chrome = spawn(CHROME, ['--headless=new', ...ROOT_USER, '--remote-debugging-port=0', '--hide-scrollbars', `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
try {
  const port = await new Promise((ok, no) => {
    let log = ''; chrome.stderr.on('data', d => { log += d; const m = log.match(/127\.0\.0\.1:(\d+)/); if (m) ok(m[1]); });
    chrome.on('error', no); chrome.on('exit', () => no(new Error('Chrome stopped: ' + log)));
  });
  // Each tab draws every eighth frame, so the long film is ready in about three minutes.
  const tab = async () => {
    const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json();
    const ws = new WebSocket(target.webSocketDebuggerUrl); await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
    let id = 0; const open = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data), p = open.get(d.id); if (p) { open.delete(d.id); d.error ? p[1](new Error(d.error.message)) : p[0](d.result); } };
    const send = (method, params = {}) => new Promise((ok, no) => { open.set(++id, [ok, no]); ws.send(JSON.stringify({ id, method, params })); });
    const run = async expression => { const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception.description); return r.result.value; };
    await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 720, deviceScaleFactor: 1.5, mobile: false });
    await send('Page.navigate', { url: 'file://' + join(HERE, film + '.html') });
    while (!await run('document.readyState === "complete" && !!window.seek')) await new Promise(ok => setTimeout(ok, 100));
    if (!await run('document.fonts.ready.then(() => document.fonts.size > 0 && document.fonts.check("800 60px Overpass"))')) throw new Error('The font did not load. Check the network.');
    const shot = async s => { await run(`seek(${s})`); return Buffer.from((await send('Page.captureScreenshot', { format: 'jpeg', quality: 97 })).data, 'base64'); };
    return { run, shot };
  };
  const tabs = await Promise.all(Array.from({ length: folder ? 1 : TABS }, tab)), { run, shot } = tabs[0];

  if (folder) for (const s of times) writeFileSync(join(folder, `${film}-${s}.jpg`), await shot(Number(s)));
  else {
    writeFileSync(join(DOCS, film + '.jpg'), await shot(POSTER[film]));
    const saved = join(DOCS, film + '.mp4'), fresh = join(profile, 'film.mp4'), sound = process.env.SOUND || (existsSync(saved) && saved);
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(FPS), '-i', '-', ...(sound ? ['-i', sound, '-map', '0:v', '-map', '1:a?', ...(process.env.SOUND ? VOICE : ['-c:a', 'copy'])] : []), '-c:v', 'libx264', ...PICTURE, ...COLOUR, '-movflags', '+faststart', fresh], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((ok, no) => { ff.on('error', no); ff.on('exit', c => c ? no(new Error('ffmpeg failed: ' + c)) : ok()); });
    done.catch(() => {}); ff.stdin.on('error', () => {});   // the loop below reports a failure, so that Chrome closes
    for (let n = 0, all = Math.round(await run('length_s()') * FPS); n < all; n += TABS) {
      const frames = await Promise.all(tabs.slice(0, all - n).map((t, i) => t.shot((n + i) / FPS)));
      if (!ff.stdin.write(Buffer.concat(frames))) await Promise.race([done, new Promise(ok => ff.stdin.once('drain', ok))]);
    }
    ff.stdin.end(); await done; copyFileSync(fresh, saved);
  }
} finally {
  await new Promise(ok => { if (chrome.exitCode !== null) return ok(); chrome.on('exit', ok); chrome.kill(); });
  chrome.stderr.destroy();   // a crash helper of Chrome can keep this pipe open, and then the script does not end
  try { rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch { console.warn('Chrome still uses ' + profile); }   // the film is ready, so this is not a failure
}
