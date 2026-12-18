import { execFileSync } from 'node:child_process';
import { copyFile, mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const TARGET_URL = 'https://budgetly.online/calculator';
const outputDir = path.resolve('capture-output');
const rawDir = path.resolve('capture-raw');
const screenshotDir = path.join(outputDir, 'screenshots');
await mkdir(screenshotDir, { recursive: true });
await mkdir(rawDir, { recursive: true });

const report = {
  target: TARGET_URL,
  capturedAt: new Date().toISOString(),
  note: 'Public page and sample values only. No account, credentials, or personal data used.',
  runs: [],
};

const targets = [
  { id: '01-free', text: 'Free · no account · nothing saved', hold: 1800 },
  { id: '02-title', text: 'COD & E-commerce Profit Calculator', hold: 1500 },
  { id: '03-gross-revenue', text: 'Gross revenue', hold: 1800 },
  { id: '04-product-cost', text: 'COGS / product cost', hold: 1800 },
  { id: '05-ad-spend', text: 'Ad spend (Meta / TikTok)', hold: 1800 },
  { id: '06-gateway-fees', text: 'Gateway & FX fees', hold: 1800 },
  { id: '07-returns', text: 'Returns / COD refusal rate', hold: 2000 },
  { id: '08-net-profit', text: 'E-com & COD — Net profit', fallback: 'Net profit', hold: 2600 },
  { id: '09-net-margin', text: 'Net margin %', hold: 2000 },
  { id: '10-break-even-roas', text: 'Break-even ROAS', hold: 2400 },
  { id: '11-real-money', text: 'Real money kept per $1', hold: 2000 },
  { id: '12-browser-privacy', text: 'No account, no email, no cookie: the maths runs in this tab and nowhere else.', fallback: 'No. The calculator runs entirely in your browser', hold: 2200 },
  { id: '13-privacy-tab', text: 'The numbers disappear when you close the tab.', fallback: 'Do you store what I type?', hold: 2000 },
  { id: '14-free-revisit', text: 'Free · no account · nothing saved', hold: 1800 },
];

async function findVisibleText(page, target) {
  const candidates = [target.text, target.fallback].filter(Boolean);
  for (const exact of [true, false]) {
    for (const text of candidates) {
      const locator = page.getByText(text, { exact });
      const count = await locator.count();
      for (let index = 0; index < count; index += 1) {
        const candidate = locator.nth(index);
        if (await candidate.isVisible()) return candidate;
      }
    }
  }
  throw new Error(`Could not find visible text for ${target.id}: ${candidates.join(' | ')}`);
}

async function installGuideCursor(page) {
  await page.evaluate(() => {
    document.getElementById('arena-guide-cursor')?.remove();
    const cursor = document.createElement('div');
    cursor.id = 'arena-guide-cursor';
    cursor.setAttribute('aria-hidden', 'true');
    cursor.style.cssText = [
      'position:fixed',
      'left:0',
      'top:0',
      'width:36px',
      'height:46px',
      'z-index:2147483647',
      'pointer-events:none',
      'transform:translate(-100px,-100px)',
      'filter:drop-shadow(0 3px 3px rgba(0,0,0,0.45))',
    ].join(';');
    cursor.innerHTML = `
      <svg width="36" height="46" viewBox="0 0 36 46" xmlns="http://www.w3.org/2000/svg">
        <path d="M5 3 L5 35 L13 27 L20 42 L26 39 L19 25 L32 25 Z"
          fill="#ffffff" stroke="#111111" stroke-width="2.5" stroke-linejoin="round"/>
      </svg>`;
    document.body.appendChild(cursor);
    document.addEventListener(
      'mousemove',
      (event) => {
        cursor.style.transform = `translate(${event.clientX - 4}px, ${event.clientY - 3}px)`;
      },
      true,
    );
  });
}

async function moveCursorSlowly(page, from, to, steps, delayMs) {
  for (let step = 1; step <= steps; step += 1) {
    const progress = step / steps;
    const x = from.x + (to.x - from.x) * progress;
    const y = from.y + (to.y - from.y) * progress;
    await page.mouse.move(x, y);
    await page.waitForTimeout(delayMs);
  }
}

async function captureRun(browser, mode) {
  const desktop = mode === 'desktop';
  const viewport = desktop ? { width: 1440, height: 1000 } : { width: 540, height: 960 };
  const context = await browser.newContext({
    viewport,
    deviceScaleFactor: 1,
    locale: 'en-US',
    recordVideo: { dir: rawDir, size: viewport },
  });
  const page = await context.newPage();
  const video = page.video();
  const run = { mode, viewport, targets: [], errors: [] };
  report.runs.push(run);

  try {
    const started = Date.now();
    const response = await page.goto(TARGET_URL, { waitUntil: 'domcontentloaded', timeout: 90000 });
    run.httpStatus = response?.status() ?? null;
    await page
      .getByText(targets[1].text, { exact: false })
      .first()
      .waitFor({ state: 'visible', timeout: 30000 });
    const titleLocator = await findVisibleText(page, targets[1]);
    await titleLocator.waitFor({ state: 'visible', timeout: 5000 });
    run.loadMs = Date.now() - started;
    const contentStarted = Date.now();
    run.title = await page.title();
    run.url = page.url();
    run.initialBodyText = (await page.locator('body').innerText()).slice(0, 12000);
    await page.waitForTimeout(1400);
    await installGuideCursor(page);
    const essentialOnly = page.getByRole('button', { name: 'Essential only', exact: true }).first();
    run.cookieDismissed = false;
    if (await essentialOnly.isVisible()) {
      const cookieBox = await essentialOnly.boundingBox();
      if (cookieBox) {
        await page.mouse.move(cookieBox.x + cookieBox.width / 2, cookieBox.y + cookieBox.height / 2, { steps: 18 });
        await page.mouse.click(cookieBox.x + cookieBox.width / 2, cookieBox.y + cookieBox.height / 2);
        run.cookieDismissed = true;
        await page.waitForTimeout(600);
      }
    }
    let cursor = { x: viewport.width - 70, y: viewport.height - 70 };
    await page.mouse.move(cursor.x, cursor.y);
    await page.waitForTimeout(400);

    run.inputs = await page.locator('input').evaluateAll((elements) =>
      elements.map((element, index) => ({
        index,
        type: element.type,
        name: element.name,
        value: element.value,
        placeholder: element.placeholder,
        ariaLabel: element.getAttribute('aria-label'),
        parentText: element.parentElement?.innerText?.slice(0, 300) ?? '',
      })),
    );

    for (const target of targets) {
      try {
        const locator = await findVisibleText(page, target);
        const rest = { x: viewport.width - 54, y: viewport.height - 72 };
        await moveCursorSlowly(page, cursor, rest, 10, 25);
        cursor = rest;
        await locator.evaluate((element) => {
          element.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
        });
        await page.waitForTimeout(1100);
        const box = await locator.boundingBox();
        if (!box) throw new Error(`No bounding box for ${target.id}`);
        const x = Math.max(8, Math.min(viewport.width - 20, box.x + Math.min(46, box.width / 2)));
        const y = Math.max(8, Math.min(viewport.height - 20, box.y + box.height / 2));
        const destination = { x, y };
        const approachStartSeconds = (Date.now() - contentStarted) / 1000;
        await moveCursorSlowly(page, cursor, destination, 36, 40);
        cursor = destination;
        const targetReachedSeconds = (Date.now() - contentStarted) / 1000;
        await page.waitForTimeout(target.hold);
        const screenshot = path.join(screenshotDir, `${mode}-${target.id}.png`);
        await page.screenshot({ path: screenshot, fullPage: false });
        run.targets.push({
          ...target,
          matchedText: (await locator.innerText()).slice(0, 300),
          box,
          cursor: { x, y },
          scrollY: await page.evaluate(() => window.scrollY),
          approachStartSeconds,
          targetReachedSeconds,
          offsetSeconds: (Date.now() - contentStarted) / 1000,
          screenshot: path.relative(outputDir, screenshot),
        });
        console.log(`${mode}: captured ${target.id} with a visible approach`);
      } catch (error) {
        const message = error instanceof Error ? error.stack : String(error);
        run.errors.push({ target: target.id, message });
        console.error(`${mode}: ${target.id}: ${message}`);
      }
    }

    run.bodyText = (await page.locator('body').innerText()).slice(0, 12000);
  } catch (error) {
    run.errors.push({ target: 'fatal', message: error instanceof Error ? error.stack : String(error) });
    await writeFile(path.join(outputDir, 'metadata.json'), JSON.stringify(report, null, 2));
    await context.close();
    throw error;
  }

  try {
    await context.close();
    const rawVideo = await video.path();
    const webm = path.join(outputDir, `budgetly-${mode}.webm`);
    await copyFile(rawVideo, webm);
    run.video = path.basename(webm);
    run.trimSeconds = Math.max(0, (run.loadMs ?? 0) / 1000);
    const mp4 = path.join(outputDir, `budgetly-${mode}.mp4`);
    try {
      execFileSync(
        'ffmpeg',
        [
          '-hide_banner',
          '-loglevel',
          'error',
          '-y',
          '-ss',
          run.trimSeconds.toFixed(3),
          '-i',
          webm,
          '-an',
          '-vf',
          'fps=30',
          '-g',
          '30',
          '-keyint_min',
          '30',
          '-sc_threshold',
          '0',
          '-c:v',
          'libx264',
          '-preset',
          'veryfast',
          '-crf',
          '18',
          '-pix_fmt',
          'yuv420p',
          '-movflags',
          '+faststart',
          mp4,
        ],
        { stdio: 'inherit' },
      );
      run.mp4 = path.basename(mp4);
      run.probe = JSON.parse(
        execFileSync(
          'ffprobe',
          [
            '-v',
            'error',
            '-show_entries',
            'format=duration,size:stream=codec_name,width,height,r_frame_rate',
            '-of',
            'json',
            mp4,
          ],
          { encoding: 'utf8' },
        ),
      );
    } catch (error) {
      run.errors.push({ target: 'postprocess', message: error instanceof Error ? error.stack : String(error) });
      console.error(`${mode}: local WebM preserved; MP4 conversion failed`);
    }
  } catch (error) {
    run.errors.push({ target: 'video', message: error instanceof Error ? error.stack : String(error) });
  }
  await writeFile(path.join(outputDir, 'metadata.json'), JSON.stringify(report, null, 2));
  console.log(`${mode}: capture finished with ${run.targets.length} guided targets`);
}

const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
try {
  await captureRun(browser, 'mobile');
  await captureRun(browser, 'desktop');
} finally {
  await browser.close();
  await writeFile(path.join(outputDir, 'metadata.json'), JSON.stringify(report, null, 2));
}
