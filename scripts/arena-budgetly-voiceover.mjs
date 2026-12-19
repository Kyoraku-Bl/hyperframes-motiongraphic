import { execFileSync } from 'node:child_process';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const outputDir = path.resolve('voiceover-output');
await mkdir(outputDir, { recursive: true });
const scriptText = await readFile(path.resolve('script.txt'), 'utf8');
const report = {
  createdAt: new Date().toISOString(),
  scriptCharacters: [...scriptText].length,
  routes: {},
};
let captureIndex = 0;

const safeName = (value) => value.replace(/[^a-z0-9._-]+/gi, '-').slice(-140);
const writeJson = async (name, value) => {
  await writeFile(path.join(outputDir, name), JSON.stringify(value, null, 2));
};

async function snapshot(page, prefix) {
  const details = await page.evaluate(() => ({
    url: location.href,
    title: document.title,
    bodyText: document.body?.innerText?.slice(0, 16000) ?? '',
    textareas: [...document.querySelectorAll('textarea')].map((el, index) => ({
      index,
      id: el.id,
      name: el.name,
      placeholder: el.placeholder,
      visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length),
      valueLength: el.value.length,
    })),
    inputs: [...document.querySelectorAll('input')].map((el, index) => ({
      index,
      type: el.type,
      id: el.id,
      name: el.name,
      placeholder: el.placeholder,
      value: el.type === 'text' ? el.value : undefined,
      visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length),
    })),
    selects: [...document.querySelectorAll('select')].map((el, index) => ({
      index,
      id: el.id,
      name: el.name,
      value: el.value,
      options: [...el.options].map((option) => ({ text: option.text, value: option.value })),
    })),
    buttons: [...document.querySelectorAll('button')].map((el, index) => ({
      index,
      id: el.id,
      text: el.innerText?.slice(0, 300),
      disabled: el.disabled,
      visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length),
    })),
    links: [...document.querySelectorAll('a')].map((el, index) => ({
      index,
      text: el.innerText?.slice(0, 300),
      href: el.href,
      visible: !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length),
    })).filter((link) => /voice|speech|generate|download|listen|login|sign/i.test(`${link.text} ${link.href}`)),
    audio: [...document.querySelectorAll('audio')].map((el, index) => ({
      index,
      id: el.id,
      src: el.currentSrc || el.src,
      controls: el.controls,
    })),
  }));
  await writeJson(`${prefix}-dom.json`, details);
  await writeFile(path.join(outputDir, `${prefix}.html`), await page.content());
  return details;
}

function attachCapture(context, page, prefix, state) {
  const events = [];
  page.on('request', (request) => {
    if (request.method() === 'POST') {
      events.push({ type: 'post', phase: state.phase, url: request.url() });
    }
  });
  page.on('response', (response) => {
    const contentType = response.headers()['content-type'] ?? '';
    const url = response.url();
    const isAudio = /^audio\//i.test(contentType) || /\.(mp3|wav|ogg|m4a)(\?|$)/i.test(url);
    events.push({
      type: 'response',
      phase: state.phase,
      status: response.status(),
      contentType,
      url: url.slice(0, 500),
      audio: isAudio,
    });
    if (!isAudio || response.status() >= 400) return;
    void response.body().then(async (body) => {
      const extension = /wav/i.test(contentType) ? 'wav' : /ogg/i.test(contentType) ? 'ogg' : /m4a|aac/i.test(contentType) ? 'm4a' : 'mp3';
      const name = `${safeName(prefix)}-${safeName(state.phase)}-${String(++captureIndex).padStart(3, '0')}.${extension}`;
      await writeFile(path.join(outputDir, name), body);
      events.push({ type: 'saved', phase: state.phase, name, bytes: body.length });
    }).catch((error) => {
      events.push({ type: 'save-error', phase: state.phase, url: url.slice(0, 500), error: String(error) });
    });
  });
  page.on('download', (download) => {
    const name = `${safeName(prefix)}-${safeName(state.phase)}-download-${String(++captureIndex).padStart(3, '0')}.mp3`;
    void download.saveAs(path.join(outputDir, name)).then(() => {
      events.push({ type: 'download', phase: state.phase, name });
    }).catch((error) => {
      events.push({ type: 'download-error', phase: state.phase, error: String(error) });
    });
  });
  return events;
}

async function generatedFiles(prefix, phase) {
  const names = await readdir(outputDir);
  return names.filter((name) => name.startsWith(`${prefix}-${phase}`) && /\.(mp3|wav|ogg|m4a)$/i.test(name));
}

async function saveLinkedAudio(context, page, prefix, phase) {
  const links = await page.locator('audio[src], audio source[src], a[href]').evaluateAll((elements) =>
    elements.map((el) => ({
      tag: el.tagName,
      text: el.innerText?.slice(0, 200) ?? '',
      url: el.currentSrc || el.src || el.href,
    })).filter((item) => item.url && (/\.(mp3|wav|ogg|m4a)(\?|$)/i.test(item.url) || /blob:/i.test(item.url))),
  );
  const saved = [];
  for (const [index, link] of links.entries()) {
    if (/^blob:/i.test(link.url)) {
      try {
        const base64 = await page.evaluate(async (url) => {
          const response = await fetch(url);
          const buffer = await response.arrayBuffer();
          let binary = '';
          for (const byte of new Uint8Array(buffer)) binary += String.fromCharCode(byte);
          return btoa(binary);
        }, link.url);
        const name = `${prefix}-${phase}-linked-${index}.mp3`;
        await writeFile(path.join(outputDir, name), Buffer.from(base64, 'base64'));
        saved.push(name);
      } catch (error) {
        report.routes[prefix].linkErrors ??= [];
        report.routes[prefix].linkErrors.push(String(error));
      }
      continue;
    }
    try {
      const response = await context.request.get(link.url);
      if (!response.ok()) continue;
      const body = await response.body();
      const name = `${prefix}-${phase}-linked-${index}.mp3`;
      await writeFile(path.join(outputDir, name), body);
      saved.push(name);
    } catch (error) {
      report.routes[prefix].linkErrors ??= [];
      report.routes[prefix].linkErrors.push(String(error));
    }
  }
  return saved;
}

async function tryFasihTTS(browser) {
  const prefix = 'fasihtts';
  const state = { phase: 'before' };
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  const events = attachCapture(context, page, prefix, state);
  const route = report.routes[prefix] = { events, steps: [] };
  try {
    const response = await page.goto('https://www.fasihtts.com/en/generate?dialect=ar-ma&voice=ar-ma-darija-male-2&source=dialect', {
      waitUntil: 'domcontentloaded', timeout: 90000,
    });
    route.httpStatus = response?.status() ?? null;
    await page.waitForTimeout(3500);
    route.initial = await snapshot(page, `${prefix}-initial`);

    const textarea = page.locator('textarea:visible').first();
    if (await textarea.count()) {
      await textarea.fill(scriptText);
      route.steps.push('filled-script');
    } else {
      route.steps.push('no-visible-textarea');
    }

    for (const select of await page.locator('select:visible').all()) {
      const options = await select.locator('option').evaluateAll((items) => items.map((item) => ({ text: item.text, value: item.value })));
      const match = options.find((option) => /ar-ma-darija-male-2/i.test(option.value) || /^omar$/i.test(option.text.trim()));
      if (match) await select.selectOption(match.value);
    }

    const buttons = page.locator('button:visible:not([disabled])');
    const count = await buttons.count();
    let clicked = false;
    for (let index = 0; index < count; index += 1) {
      const button = buttons.nth(index);
      const text = (await button.innerText()).trim();
      if (/generate|convert|create|listen|speech/i.test(text) && !/sign|log\s*in|starter|draft|import/i.test(text)) {
        route.steps.push(`click:${text}`);
        state.phase = 'after';
        await button.click();
        clicked = true;
        break;
      }
    }
    if (!clicked) route.steps.push('no-generate-button-clicked');

    const deadline = Date.now() + 120000;
    while (Date.now() < deadline) {
      await page.waitForTimeout(2000);
      const files = await generatedFiles(prefix, 'after');
      if (files.length) {
        route.steps.push(`audio-response:${files.join(',')}`);
        break;
      }
      const download = page.getByRole('button', { name: /download|mp3/i }).first();
      if (await download.count() && await download.isVisible().catch(() => false)) {
        route.steps.push('download-button-visible');
        await download.click().catch(() => {});
        await page.waitForTimeout(2500);
        break;
      }
    }
    await saveLinkedAudio(context, page, prefix, 'after');
    route.final = await snapshot(page, `${prefix}-final`);
    route.files = (await readdir(outputDir)).filter((name) => name.startsWith(prefix) && /\.(mp3|wav|ogg|m4a)$/i.test(name));
    route.success = route.files.some((name) => name.includes('-after'));
  } catch (error) {
    route.error = error instanceof Error ? error.stack : String(error);
    await snapshot(page, `${prefix}-error`).catch(() => {});
  } finally {
    await writeJson(`${prefix}-events.json`, events);
    await context.close();
  }
}

async function probeBadr(browser) {
  const prefix = 'badr';
  const state = { phase: 'sample' };
  const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  const events = attachCapture(context, page, prefix, state);
  const route = report.routes[prefix] = { events, steps: [] };
  try {
    const response = await page.goto('https://json2video.com/ai-voices/elevenlabs/voices/pNCAEmZFNur1TpjR9TC0/', {
      waitUntil: 'domcontentloaded', timeout: 90000,
    });
    route.httpStatus = response?.status() ?? null;
    await page.waitForTimeout(4000);
    route.initial = await snapshot(page, `${prefix}-initial`);
    await saveLinkedAudio(context, page, prefix, 'sample');
    await page.waitForTimeout(2500);

    const create = page.getByRole('link', { name: /create voiceover/i }).first();
    if (await create.count()) {
      route.createHref = await create.getAttribute('href');
      await create.click();
      await page.waitForLoadState('domcontentloaded').catch(() => {});
      await page.waitForTimeout(2500);
      route.steps.push(`create-destination:${page.url()}`);
      route.createDestination = await snapshot(page, `${prefix}-create`);
      route.accountRequired = /log\s*in|sign\s*in|sign\s*up|create your account/i.test(page.url() + await page.locator('body').innerText());
    } else {
      route.steps.push('no-create-voiceover-link');
    }
    route.files = (await readdir(outputDir)).filter((name) => name.startsWith(prefix) && /\.(mp3|wav|ogg|m4a)$/i.test(name));
  } catch (error) {
    route.error = error instanceof Error ? error.stack : String(error);
    await snapshot(page, `${prefix}-error`).catch(() => {});
  } finally {
    await writeJson(`${prefix}-events.json`, events);
    await context.close();
  }
}

const browser = await chromium.launch({ headless: true });
try {
  await probeBadr(browser);
  await writeJson('report.json', report);
  await tryFasihTTS(browser);
} finally {
  await browser.close();
}

await writeJson('report.json', report);
const mediaFiles = (await readdir(outputDir)).filter((name) => /\.(mp3|wav|ogg|m4a)$/i.test(name));
const probes = {};
for (const name of mediaFiles) {
  try {
    probes[name] = JSON.parse(execFileSync('ffprobe', [
      '-v', 'error', '-show_entries', 'format=duration,size:stream=codec_name,sample_rate,channels',
      '-of', 'json', path.join(outputDir, name),
    ], { encoding: 'utf8' }));
  } catch (error) {
    probes[name] = { error: String(error) };
  }
}
await writeJson('media-probe.json', probes);
console.log(JSON.stringify({ routes: Object.fromEntries(Object.entries(report.routes).map(([key, value]) => [key, {
  success: value.success,
  accountRequired: value.accountRequired,
  files: value.files,
  error: value.error,
  steps: value.steps,
}])) }, null, 2));
