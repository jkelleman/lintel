// Renders stage.html frame by frame. From the repo root: python3 -m http.server 8765 &, then
// npm i puppeteer-core && node scripts/demo/render.js /tmp/frames 24
// and encode with ffmpeg (see docs/assets for the output sizes).
const puppeteer = require('puppeteer-core');
const fs = require('fs');
(async () => {
  const out = process.argv[2] || 'frames';
  const fps = Number(process.argv[3] || 24);
  const only = process.argv[4] ? process.argv[4].split(',').map(Number) : null;
  fs.mkdirSync(out, { recursive: true });
  const browser = await puppeteer.launch({
    executablePath: '/usr/bin/google-chrome',
    args: ['--no-sandbox', '--disable-gpu', '--hide-scrollbars', '--font-render-hinting=none'],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1000, height: 706, deviceScaleFactor: 2 });
  await page.goto('http://127.0.0.1:8765/scripts/demo/stage.html', { waitUntil: 'networkidle0' });
  await page.evaluate(() => window.ready);
  const times = only || Array.from({ length: Math.round(30.25 * fps) }, (_, i) => i / fps);
  for (let i = 0; i < times.length; i++) {
    await page.evaluate(t => window.render(t), times[i]);
    const name = only ? `t${times[i]}` : String(i).padStart(4, '0');
    await page.screenshot({ path: `${out}/${name}.jpg`, type: 'jpeg', quality: 92 });
  }
  await browser.close();
})();
