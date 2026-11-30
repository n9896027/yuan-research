#!/usr/bin/env node
/**
 * build_and_verify_pdf.mjs — Zero-npm-dependency Two-Pass Chromium Pipe-CDP PDF Compiler & Visual QA Inspector.
 *
 * Uses `--remote-debugging-pipe` (fd 3/4) — zero TCP sockets, zero race conditions, strict timeouts,
 * isolated ephemeral `--user-data-dir` (never touches user's browser session).
 */
import { spawn, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === '--doc') args.doc = argv[++i];
    else if (argv[i] === '--out-dir') args.outDir = argv[++i];
  }
  if (!args.doc || !args.outDir) {
    console.error('Usage: node build_and_verify_pdf.mjs --doc <06-report-doc.json> --out-dir <dist>');
    process.exit(1);
  }
  return { docPath: path.resolve(args.doc), outDir: path.resolve(args.outDir) };
}

function findChromeExecutable() {
  const candidates = [];
  if (process.env.CHROME_PATH) candidates.push(process.env.CHROME_PATH);
  if (process.env.PLAYWRIGHT_EXECUTABLE_PATH) candidates.push(process.env.PLAYWRIGHT_EXECUTABLE_PATH);

  const pwCache = path.join(os.homedir(), 'Library', 'Caches', 'ms-playwright');
  if (fs.existsSync(pwCache)) {
    for (const entry of fs.readdirSync(pwCache).sort().reverse()) {
      if (entry.startsWith('chromium_headless_shell-')) {
        candidates.push(
          path.join(pwCache, entry, 'chrome-headless-shell-mac-arm64', 'chrome-headless-shell'),
          path.join(pwCache, entry, 'chrome-mac', 'headless_shell')
        );
      }
      if (entry.startsWith('chromium-')) {
        candidates.push(
          path.join(pwCache, entry, 'chrome-mac-arm64', 'Google Chrome for Testing.app', 'Contents', 'MacOS', 'Google Chrome for Testing'),
          path.join(pwCache, entry, 'chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium')
        );
      }
    }
  }
  candidates.push(
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'
  );
  for (const c of candidates) {
    if (c && fs.existsSync(c)) return c;
  }
  throw new Error('No local Chromium / Google Chrome executable found.');
}

class PipeCDP {
  constructor(proc) {
    this.proc = proc;
    this.pipeWrite = proc.stdio[3];
    this.pipeRead = proc.stdio[4];
    this.nextId = 1;
    this.pending = new Map();
    this.buf = '';

    this.pipeRead.setEncoding('utf8');
    this.pipeRead.on('data', (chunk) => {
      this.buf += chunk;
      let idx;
      while ((idx = this.buf.indexOf('\0')) !== -1) {
        const raw = this.buf.slice(0, idx);
        this.buf = this.buf.slice(idx + 1);
        if (!raw.trim()) continue;
        const msg = JSON.parse(raw);
        if (msg.id && this.pending.has(msg.id)) {
          const { resolve, reject, timer } = this.pending.get(msg.id);
          clearTimeout(timer);
          this.pending.delete(msg.id);
          if (msg.error) reject(new Error(`CDP ${msg.error.code}: ${msg.error.message}`));
          else resolve(msg.result);
        }
      }
    });
  }

  send(method, params = {}, sessionId = undefined, timeoutMs = 15000) {
    const id = this.nextId++;
    const payload = { id, method, params };
    if (sessionId) payload.sessionId = sessionId;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`CDP timeout (${timeoutMs}ms) on ${method}`));
      }, timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      this.pipeWrite.write(JSON.stringify(payload) + '\0');
    });
  }
}

function launchPipeBrowser(chromeBin, userDataDir) {
  const isHeadlessShell = path.basename(chromeBin).includes('headless');
  const flags = [
    ...(isHeadlessShell ? [] : ['--headless=new']),
    '--remote-debugging-pipe',
    `--user-data-dir=${userDataDir}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--disable-background-networking',
    '--disable-sync',
    '--disable-extensions',
    '--allow-file-access-from-files',
    'about:blank',
  ];
  const proc = spawn(chromeBin, flags, {
    stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'],
  });
  return { proc, cdp: new PipeCDP(proc) };
}

async function renderHtmlToPdf(cdp, htmlFilePath, pdfFilePath, docMeta) {
  const { targetId } = await cdp.send('Target.createTarget', { url: pathToFileURL(htmlFilePath).href });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  await cdp.send('Page.enable', {}, sessionId);
  await cdp.send('Runtime.enable', {}, sessionId);
  await cdp.send('Emulation.setEmulatedMedia', { media: 'print' }, sessionId);

  // Poll readyState + images + fonts deterministically (immune to early loadEventFired race)
  const auditEval = await cdp.send(
    'Runtime.evaluate',
    {
      awaitPromise: true,
      returnByValue: true,
      expression: `(async () => {
        const deadline = Date.now() + 8000;
        while (document.readyState !== 'complete' && Date.now() < deadline) {
          await new Promise(r => setTimeout(r, 30));
        }
        if (document.fonts && document.fonts.ready) await document.fonts.ready;
        for (const img of Array.from(document.querySelectorAll('img'))) {
          if (!img.complete) {
            await new Promise(res => {
              img.addEventListener('load', res, { once: true });
              img.addEventListener('error', res, { once: true });
              setTimeout(res, 1500);
            });
          }
        }
        await new Promise(r => setTimeout(r, 40));
        const imgs = Array.from(document.querySelectorAll('img'));
        const brokenImages = imgs.filter(img => !img.complete || img.naturalWidth === 0).map(i => i.alt || 'unnamed');
        const svgs = document.querySelectorAll('svg').length;
        const rootW = document.documentElement.clientWidth || 794;
        let overflowCount = 0;
        for (const el of document.querySelectorAll('.report-section, .chart-block, table.consulting-table, .diagram-card')) {
          const rect = el.getBoundingClientRect();
          if (rect.width > rootW + 8) overflowCount++;
        }

        // Bento-Dense Page Budget Check & Auto-Fit
        const bentoPages = Array.from(document.querySelectorAll('.bento-page'));
        const bentoMetrics = [];
        for (const bp of bentoPages) {
          if (bp.scrollHeight > bp.clientHeight + 2) {
            bp.classList.add('bento-compact-fit');
          }
          // Measure actual content utilization (height used before flex-auto footer)
          const footer = bp.querySelector('.bento-footer');
          let usedPx = bp.scrollHeight;
          if (footer) {
            const prev = footer.previousElementSibling;
            if (prev) {
              const pRect = bp.getBoundingClientRect();
              const prevRect = prev.getBoundingClientRect();
              const fRect = footer.getBoundingClientRect();
              usedPx = (prevRect.bottom - pRect.top) + fRect.height + 24;
            }
          }
          const utilPct = Math.round((usedPx / Math.max(bp.clientHeight, 1)) * 1000) / 10;
          const overflowPx = Math.max(0, Math.round(bp.scrollHeight - bp.clientHeight));
          if (overflowPx > 3) overflowCount++;
          bentoMetrics.push({ id: bp.id || 'page', utilizationPct: utilPct, overflowPx });
        }
        return { brokenImages, svgs, overflowCount, bentoMetrics };
      })()`,
    },
    sessionId,
    15000
  );

  const domAudit = auditEval.result.value;
  const isCustomPaged = docMeta.layout === '16x9-consulting' || docMeta.layout === 'a4-bento-dense';
  const safeShortTitle = String(docMeta.short_title || docMeta.title || 'YUAN RESEARCH')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .slice(0, 48);
  const safeDate = String(docMeta.date || '').replace(/[^0-9A-Za-z._-]/g, '');

  const printParams = {
    printBackground: true,
    preferCSSPageSize: true,
    scale: 1.0,
    generateDocumentOutline: true,
    displayHeaderFooter: !isCustomPaged,
  };

  if (!isCustomPaged) {
    printParams.headerTemplate = `
      <div style="width:100%;padding:0 15mm;font-family:-apple-system,'PingFang SC',sans-serif;font-size:7.5px;color:#6B7280;display:flex;justify-content:space-between;align-items:center;">
        <span>${safeShortTitle}</span>
        <span>${safeDate}</span>
      </div>`;
    printParams.footerTemplate = `
      <div style="width:100%;padding:0 15mm;font-family:ui-monospace,Menlo,monospace;font-size:7.5px;color:#6B7280;display:flex;justify-content:space-between;align-items:center;">
        <span>YUAN-RESEARCH · VERIFIED EVIDENCE LEDGER</span>
        <span>PAGE <span class="pageNumber"></span> / <span class="totalPages"></span></span>
      </div>`;
  }

  const pdfRes = await cdp.send('Page.printToPDF', printParams, sessionId, 20000);
  fs.writeFileSync(pdfFilePath, Buffer.from(pdfRes.data, 'base64'));
  await cdp.send('Target.closeTarget', { targetId });
  return domAudit;
}

async function main() {
  const { docPath, outDir } = parseArgs(process.argv);
  fs.mkdirSync(outDir, { recursive: true });

  const rawDoc = JSON.parse(fs.readFileSync(docPath, 'utf8'));
  const docMeta = rawDoc.meta || {};
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'yuan-research-cdp-'));
  const probeDocPath = path.join(tmpDir, 'probe-doc.json');
  const probeHtmlPath = path.join(tmpDir, 'probe.html');
  const probePdfPath = path.join(tmpDir, 'probe.pdf');
  const resolvedDocPath = path.join(tmpDir, 'resolved-doc.json');
  const finalHtmlPath = path.join(outDir, 'report.html');
  const finalPdfPath = path.join(outDir, 'report.pdf');

  const origParent = path.dirname(docPath);
  const rewriteNode = (node) => {
    if (Array.isArray(node)) return node.map(rewriteNode);
    if (node && typeof node === 'object') {
      const out = {};
      for (const [k, v] of Object.entries(node)) {
        if ((k === 'svg_path' || k === 'image_path' || k === 'kpi_strip_svg') && typeof v === 'string' && v) {
          out[k] = path.resolve(origParent, v);
        } else {
          out[k] = rewriteNode(v);
        }
      }
      return out;
    }
    return node;
  };
  const absDoc = rewriteNode(rawDoc);
  fs.writeFileSync(probeDocPath, JSON.stringify(absDoc, null, 2));

  execFileSync('python3', [path.join(SCRIPT_DIR, 'assemble_html.py'), '--doc', probeDocPath, '--out', probeHtmlPath, '--probe-toc'], {
    stdio: 'inherit',
  });

  const chromeBin = findChromeExecutable();
  const userDataDir = path.join(tmpDir, 'chrome-profile');
  fs.mkdirSync(userDataDir, { recursive: true });

  let chromeProc = null;
  try {
    const { proc, cdp } = launchPipeBrowser(chromeBin, userDataDir);
    chromeProc = proc;

    // Pass 1: Measure exact physical PDF pages via probe links
    await renderHtmlToPdf(cdp, probeHtmlPath, probePdfPath, docMeta);
    const probeJsonStr = execFileSync('swift', [path.join(SCRIPT_DIR, 'pdf_qa_helper.swift'), 'probe', probePdfPath], {
      encoding: 'utf8',
    });
    const probeInfo = JSON.parse(probeJsonStr);

    // Pass 2: Inject resolved TOC page numbers and compile final HTML + PDF
    absDoc._resolved_toc_pages = probeInfo.tocPages || {};
    fs.writeFileSync(resolvedDocPath, JSON.stringify(absDoc, null, 2));
    execFileSync('python3', [path.join(SCRIPT_DIR, 'assemble_html.py'), '--doc', resolvedDocPath, '--out', finalHtmlPath], {
      stdio: 'inherit',
    });

    const finalDomAudit = await renderHtmlToPdf(cdp, finalHtmlPath, finalPdfPath, docMeta);

    // Stage 7: Render every real PDF page via macOS PDFKit and generate QA contact sheet
    const qaJsonStr = execFileSync('swift', [path.join(SCRIPT_DIR, 'pdf_qa_helper.swift'), 'render', finalPdfPath, outDir], {
      encoding: 'utf8',
    });
    const qaInfo = JSON.parse(qaJsonStr);

    const manifest = {
      status:
        finalDomAudit.brokenImages.length === 0 &&
        finalDomAudit.overflowCount === 0 &&
        qaInfo.nearBlankPages.length === 0
          ? 'PASS'
          : 'WARN_NEEDS_LAYOUT_REVIEW',
      chromeExecutable: chromeBin,
      layout: docMeta.layout || 'a4-editorial',
      theme: docMeta.theme || 'economist',
      pageCount: qaInfo.pageCount,
      outlineTopLevelCount: qaInfo.outlineTopLevelCount ?? 0,
      annotationCount: qaInfo.annotationCount ?? 0,
      resolvedTocPages: probeInfo.tocPages,
      domAudit: finalDomAudit,
      nearBlankPages: qaInfo.nearBlankPages,
      deliverables: {
        html: finalHtmlPath,
        pdf: finalPdfPath,
        contactSheet: qaInfo.contactSheet,
        pagesDir: qaInfo.pagesDir,
      },
    };
    const manifestPath = path.join(outDir, 'qa-manifest.json');
    fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + '\n');
    console.log(JSON.stringify(manifest, null, 2));

    if (finalDomAudit.brokenImages.length > 0) {
      console.error('ERROR: Broken images detected:', finalDomAudit.brokenImages);
      process.exitCode = 1;
    }
  } finally {
    if (chromeProc) {
      try {
        chromeProc.stdio[3].destroy();
        chromeProc.stdio[4].destroy();
      } catch {}
      chromeProc.kill('SIGKILL');
    }
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
