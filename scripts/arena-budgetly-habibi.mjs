import { execFileSync } from 'node:child_process';
import { mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const outputDir = path.resolve('habibi-output');
await mkdir(outputDir, { recursive: true });
const scriptText = await readFile(path.resolve('script.txt'), 'utf8');
const referenceText = 'إذا بغيتي شي صوت باللهجة المغربية للإعلانات ديالك هذا أحسن واحد غادي تلقاه.';
const phrases = scriptText.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
const report = { createdAt: new Date().toISOString(), phrases, attempts: [] };
const baseURL = 'https://chenxie95-habibi-tts.hf.space';

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1440, height: 1100 } });
const page = await context.newPage();
const network = [];
page.on('response', (response) => {
  if (/gradio_api|queue\/join|queue\/data|upload|file=/i.test(response.url())) {
    network.push({ status: response.status(), url: response.url().slice(0, 500) });
  }
});

try {
  const response = await page.goto(baseURL, { waitUntil: 'domcontentloaded', timeout: 90000 });
  report.httpStatus = response?.status() ?? null;
  await page.waitForTimeout(7000);
  await writeFile(path.join(outputDir, 'initial.html'), await page.content());
  report.initialText = (await page.locator('body').innerText()).slice(0, 16000);

  // Use the demo's own posted MAR sample and exact transcript. This is not an
  // uploaded user voice and does not require an account.
  const marExample = page.getByText('MAR.mp3', { exact: true }).first();
  report.marExampleCount = await marExample.count();
  if (await marExample.count()) {
    await marExample.click();
    await page.waitForTimeout(2000);
  }

  const dropdowns = page.getByRole('combobox');
  report.dropdownCount = await dropdowns.count();
  if (await dropdowns.count() >= 2) {
    await dropdowns.nth(0).fill('MAR (Moroccan or Darija)');
    await page.getByText('MAR (Moroccan or Darija)', { exact: true }).last().click();
    await page.waitForTimeout(1000);
    await dropdowns.nth(1).fill('Specialized');
    await page.getByText('Specialized', { exact: true }).last().click();
    await page.waitForTimeout(1000);
  }

  const referenceInput = page.locator('input[type=file]').first();
  report.fileInputCount = await page.locator('input[type=file]').count();
  await referenceInput.setInputFiles(path.resolve('MAR.mp3'));
  await page.waitForTimeout(1500);

  const textboxes = page.getByRole('textbox');
  report.textboxCount = await textboxes.count();
  const visibleTextboxes = page.locator('textarea:visible, input[type=text]:visible');
  report.visibleTextboxCount = await visibleTextboxes.count();
  const labels = await page.locator('label').allTextContents();
  report.labels = labels;

  // Gradio's visible ordering is reference transcript then generation text.
  const referenceBox = page.getByLabel('Reference Text', { exact: true });
  const generationBox = page.getByLabel('Text to Generate', { exact: true });
  if (await referenceBox.count()) await referenceBox.fill(referenceText);
  else await visibleTextboxes.nth(0).fill(referenceText);

  const synthesize = page.getByRole('button', { name: 'Synthesize', exact: true }).first();
  report.synthesizeCount = await synthesize.count();
  await writeFile(path.join(outputDir, 'before-generation.html'), await page.content());

  for (let index = 0; index < phrases.length; index += 1) {
    const attempt = { index: index + 1, text: phrases[index], startedAt: new Date().toISOString() };
    report.attempts.push(attempt);
    try {
      if (await generationBox.count()) await generationBox.fill(phrases[index]);
      else await visibleTextboxes.nth(1).fill(phrases[index]);
      await synthesize.click();
      const outputName = `habibi-mar-${String(index + 1).padStart(2, '0')}.wav`;
      const audio = page.locator('audio').last();
      const started = Date.now();
      let source = '';
      while (Date.now() - started < 240000) {
        await page.waitForTimeout(2000);
        const candidates = await page.locator('audio').evaluateAll((elements) => elements.map((el) => ({
          src: el.currentSrc || el.src,
          blob: el.querySelector('source')?.src ?? '',
        })).filter((item) => item.src || item.blob));
        const candidate = candidates.reverse().find((item) => /file=|blob:|\.wav/i.test(`${item.src} ${item.blob}`));
        if (candidate) source = candidate.src || candidate.blob;
        const errorText = await page.locator('body').innerText();
        if (/error|exception|failed|quota|gpu/i.test(errorText.slice(-2500))) {
          attempt.bodyTail = errorText.slice(-2500);
        }
        if (source && !source.includes('MAR.mp3')) {
          await page.waitForTimeout(1500);
          break;
        }
      }
      attempt.audioSource = source;
      if (!source) throw new Error('No synthesized audio URL appeared before timeout');
      if (source.startsWith('blob:')) {
        const base64 = await page.evaluate(async (url) => {
          const response = await fetch(url);
          const bytes = new Uint8Array(await response.arrayBuffer());
          let binary = '';
          for (const byte of bytes) binary += String.fromCharCode(byte);
          return btoa(binary);
        }, source);
        await writeFile(path.join(outputDir, outputName), Buffer.from(base64, 'base64'));
      } else {
        const download = await context.request.get(new URL(source, baseURL).href);
        if (!download.ok()) throw new Error(`Audio download returned ${download.status()}`);
        await writeFile(path.join(outputDir, outputName), await download.body());
      }
      attempt.output = outputName;
      attempt.probe = JSON.parse(execFileSync('ffprobe', [
        '-v', 'error', '-show_entries', 'format=duration,size:stream=codec_name,sample_rate,channels',
        '-of', 'json', path.join(outputDir, outputName),
      ], { encoding: 'utf8' }));
      attempt.success = true;
    } catch (error) {
      attempt.error = error instanceof Error ? error.stack : String(error);
      await writeFile(path.join(outputDir, `attempt-${index + 1}-error.html`), await page.content());
      break;
    }
    await writeFile(path.join(outputDir, 'report.json'), JSON.stringify(report, null, 2));
  }
} catch (error) {
  report.fatal = error instanceof Error ? error.stack : String(error);
  await writeFile(path.join(outputDir, 'fatal.html'), await page.content()).catch(() => {});
} finally {
  report.network = network;
  await writeFile(path.join(outputDir, 'report.json'), JSON.stringify(report, null, 2));
  await browser.close();
}

const files = await readdir(outputDir);
console.log(JSON.stringify({
  fatal: report.fatal,
  attempts: report.attempts,
  media: files.filter((name) => /\.(wav|mp3|ogg)$/i.test(name)),
}, null, 2));
if (!report.attempts.some((attempt) => attempt.success)) process.exitCode = 2;
