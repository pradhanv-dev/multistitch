/*
 * multistitch — browser-side mirror of the Python CLI.
 *
 * The Python package handles the CLI workflow; this file is the browser demo.
 * Both share the same algorithm: token-Jaccard header reconciliation with
 * a 0.34 default threshold, schema union, per-row error isolation, and
 * UTF-8 BOM output for Excel.
 */

(() => {
  'use strict';

  // ============================================================
  // State
  // ============================================================

  /** @type {{file: File, info: SniffInfo, headers: string[]}[]} */
  let stagedFiles = [];
  /** @type {{rows: string[][], headers: string[]} | null} */
  let lastMergeResult = null;

  // ============================================================
  // Format detection (mirror of multistitch.sniff in Python)
  // ============================================================

  /**
   * @typedef {Object} SniffInfo
   * @property {string} delimiter
   * @property {'utf-8'|'utf-8-sig'|'cp1252'|'latin-1'} encoding
   * @property {boolean} hasBom
   * @property {'\r\n'|'\n'} lineEnding
   */

  const DELIMITERS = ',;\t|';

  /**
   * Strip a leading UTF-8 BOM if present.
   * @param {string} text
   * @returns {{text: string, hasBom: boolean}}
   */
  function stripBom(text) {
    if (text.charCodeAt(0) === 0xFEFF) {
      return { text: text.slice(1), hasBom: true };
    }
    return { text, hasBom: false };
  }

  /**
   * Try decoding a buffer as utf-8; fall back to latin-1 (which always succeeds).
   * @param {ArrayBuffer} buf
   * @returns {{text: string, encoding: string}}
   */
  function decodeBuffer(buf) {
    const utf8 = new TextDecoder('utf-8', { fatal: true });
    try {
      const bytes = new Uint8Array(buf);
      // Check for BOM
      const hasBom = bytes[0] === 0xEF && bytes[1] === 0xBB && bytes[2] === 0xBF;
      if (hasBom) {
        const body = buf.slice(3);
        return { text: utf8.decode(body), encoding: 'utf-8-sig' };
      }
      return { text: utf8.decode(buf), encoding: 'utf-8' };
    } catch (_e) {
      // latin-1 decodes any byte sequence
      const latin1 = new TextDecoder('latin-1');
      return { text: latin1.decode(buf), encoding: 'latin-1' };
    }
  }

  /**
   * Detect delimiter by counting occurrences in the first non-empty line.
   * @param {string} sample
   * @returns {string}
   */
  function detectDelimiter(sample) {
    const firstLine = (sample.split(/\r?\n/).find(l => l.trim()) || '');
    let best = ',';
    let bestCount = 0;
    for (const d of DELIMITERS) {
      const n = firstLine.split(d).length - 1;
      if (n > bestCount) {
        best = d;
        bestCount = n;
      }
    }
    return best;
  }

  /**
   * Sniff a CSV file's format from its raw bytes.
   * @param {ArrayBuffer} buf
   * @returns {SniffInfo}
   */
  function sniff(buf) {
    const { text, encoding } = decodeBuffer(buf);
    const hasBom = encoding === 'utf-8-sig';
    const lineEnding = text.includes('\r\n') ? '\r\n' : '\n';
    const delimiter = detectDelimiter(text);
    return { delimiter, encoding, hasBom, lineEnding };
  }

  // ============================================================
  // Header reconciliation (mirror of multistitch.reconcile in Python)
  // ============================================================

  const PUNCT_RE = /[^\w\s]/g;
  const WS_RE = /\s+/g;

  /**
   * Normalize a header: lowercase, strip, collapse punctuation to underscores.
   * @param {string} h
   * @returns {string}
   */
  function normalize(h) {
    return h.trim()
      .toLowerCase()
      .replace(PUNCT_RE, ' ')
      .replace(WS_RE, '_')
      .replace(/^_+|_+$/g, '');
  }

  /**
   * Tokenize a normalized header on underscores. Empty tokens dropped.
   * @param {string} key
   * @returns {Set<string>}
   */
  function tokens(key) {
    return new Set(key.split('_').filter(Boolean));
  }

  /**
   * Two tokens refer to the same word: exact match, or one is a prefix of
   * the other with the shorter at least 3 chars ("cust"/"customer",
   * "amt"/"amount" style abbreviations that plain Jaccard scores as 0).
   */
  function tokensMatch(a, b) {
    if (a === b) return true;
    const [short, long_] = a.length <= b.length ? [a, b] : [b, a];
    return short.length >= 3 && long_.startsWith(short);
  }

  /**
   * Abbreviation-tolerant token similarity (Jaccard over matched tokens).
   * Matches the Python multistitch.reconcile._jaccard.
   */
  function jaccard(a, b) {
    const sa = tokens(a);
    const sb = tokens(b);
    if (sa.size === 0 || sb.size === 0) return 0;
    // Separator-insensitive exact match: "order_id" == "orderid".
    if (a.replace(/_/g, '') === b.replace(/_/g, '')) return 1;
    let matched = 0;
    for (const ta of sa) {
      for (const tb of sb) {
        if (tokensMatch(ta, tb)) { matched++; break; }
      }
    }
    const union = sa.size + sb.size - matched;
    return union === 0 ? 0 : matched / union;
  }

  /**
   * Reconcile header rows into a canonical column order.
   * @param {string[][]} filesHeaders
   * @param {number} threshold
   * @returns {{canonicalOrder: string[], groups: Object<string, string[]>}}
   */
  function reconcileHeaders(filesHeaders, threshold = 0.34) {
    /** @type {string[]} */
    const canonicalOrder = [];
    /** @type {Object<string, string[]>} */
    const groups = {};
    /** @type {string[]} */
    const groupOrder = [];

    for (const headers of filesHeaders) {
      for (const original of headers) {
        const key = normalize(original);

        // 1. Exact match after normalize
        if (key in groups) {
          if (!groups[key].includes(original)) groups[key].push(original);
          continue;
        }

        // 2. Fuzzy match
        let bestKey = null;
        let bestScore = -1;
        for (const existing of groupOrder) {
          const score = jaccard(key, existing);
          if (score > bestScore) {
            bestScore = score;
            bestKey = existing;
          }
        }

        if (bestKey !== null && bestScore >= threshold) {
          if (!groups[bestKey].includes(original)) groups[bestKey].push(original);
        } else {
          groups[key] = [original];
          groupOrder.push(key);
          canonicalOrder.push(key);
        }
      }
    }

    return { canonicalOrder, groups };
  }

  // ============================================================
  // Core merge (mirror of multistitch.merger.merge in Python)
  // ============================================================

  /**
   * Merge an array of parsed files into a single output.
   * @param {{file: File, info: SniffInfo, headers: string[], rows: string[][]}[]} files
   * @param {string} sourceCol
   * @param {number} threshold
   * @returns {{
   *   columns: string[],
   *   rows: string[][],
   *   rowErrors: {source: string, rowNumber: number, message: string, data: string[]}[],
   *   fileErrors: string[]
   * }}
   */
  function merge(files, sourceCol, threshold) {
    const fileErrors = [];
    const validFiles = files.filter(f => {
      if (!f.headers || f.headers.length === 0) {
        fileErrors.push(`${f.file.name}: no header row`);
        return false;
      }
      return true;
    });

    const { canonicalOrder, groups } = validFiles.length > 0
      ? reconcileHeaders(validFiles.map(f => f.headers), threshold)
      : { canonicalOrder: [], groups: {} };

    const columns = [sourceCol, ...canonicalOrder];

    /** @type {Object<string, string>} */
    const origToCanonical = {};
    for (const canonical of Object.keys(groups)) {
      for (const orig of groups[canonical]) {
        origToCanonical[orig] = canonical;
      }
    }

    /** @type {string[][]} */
    const outRows = [];
    /** @type {{source: string, rowNumber: number, message: string, data: string[]}[]} */
    const rowErrors = [];

    for (const f of validFiles) {
      const colIndex = {};
      f.headers.forEach((h, i) => { colIndex[h] = i; });
      f.rows.forEach((row, i) => {
        const rowNumber = i + 2; // +1 for 1-index, +1 for header
        if (row.length !== f.headers.length) {
          rowErrors.push({
            source: f.file.name,
            rowNumber,
            message: `expected ${f.headers.length} fields, got ${row.length}`,
            data: row,
          });
          return;
        }
        const outRow = [f.file.name];
        for (const canonical of canonicalOrder) {
          let value = '';
          for (const origHeader of Object.keys(colIndex)) {
            if (origToCanonical[origHeader] === canonical) {
              value = row[colIndex[origHeader]];
              break;
            }
          }
          outRow.push(value);
        }
        outRows.push(outRow);
      });
    }

    return { columns, rows: outRows, rowErrors, fileErrors };
  }

  // ============================================================
  // File reading (CSV via PapaParse, XLSX via SheetJS)
  // ============================================================

  /** True if the file extension suggests XLSX (Excel workbook). */
  function isXlsxFile(file) {
    const name = (file.name || '').toLowerCase();
    return name.endsWith('.xlsx') || name.endsWith('.xlsm');
  }

  /**
   * Read one file: CSV (PapaParse + sniffer) or XLSX (SheetJS first sheet).
   * Returns null if parsing fails badly.
   * @param {File} file
   * @returns {Promise<{file: File, info: object, headers: string[], rows: string[][]} | null>}
   */
  async function readFile(file) {
    if (isXlsxFile(file)) {
      return readXlsxFile(file);
    }
    return readCsvFile(file);
  }

  /** Read a CSV/TSV/TXT file using PapaParse + the sniffer. */
  async function readCsvFile(file) {
    const buf = await file.arrayBuffer();
    const info = sniff(buf);
    const text = new TextDecoder(info.encoding).decode(buf);
    return new Promise((resolve) => {
      Papa.parse(text, {
        delimiter: info.delimiter,
        skipEmptyLines: true,
        complete: (results) => {
          if (!results.data || results.data.length === 0) {
            resolve(null);
            return;
          }
          const headers = results.data[0];
          const rows = results.data.slice(1);
          resolve({ file, info, headers, rows });
        },
        error: () => resolve(null),
      });
    });
  }

  /**
   * Read an XLSX file using SheetJS (loaded via vendor/xlsx.full.min.js).
   * - Reads only the FIRST sheet (matches Excel's default behavior and the
   *   Python merger's behavior).
   * - Stringifies all cells: numbers/booleans/dates become plain text.
   * - Empty cells become '' (not "null" or "None").
   * - Short rows are padded to header width with empty cells (Excel behavior).
   */
  async function readXlsxFile(file) {
    const buf = await file.arrayBuffer();
    // SheetJS global `XLSX` is loaded synchronously by vendor/xlsx.full.min.js
    if (typeof XLSX === 'undefined') {
      console.error('SheetJS not loaded — check vendor/xlsx.full.min.js');
      return null;
    }
    let workbook;
    try {
      // type:'array' means we're passing an ArrayBuffer; cellDates:true returns
      // dates as JS Date objects so we can format them consistently with the
      // Python side (isoformat for date, '' for None).
      workbook = XLSX.read(buf, { type: 'array', cellDates: true });
    } catch (e) {
      console.error('Failed to parse XLSX:', file.name, e);
      return null;
    }
    const firstSheetName = workbook.SheetNames[0];
    if (!firstSheetName) return null;
    const sheet = workbook.Sheets[firstSheetName];
    // sheet_to_json with header:1 returns array-of-arrays (matches CSV shape)
    const all = XLSX.utils.sheet_to_json(sheet, {
      header: 1,
      raw: false,           // format numbers/dates as strings (not raw values)
      defval: '',           // empty cells -> '' (default is undefined)
      blankrows: false,     // skip fully-empty rows
    });
    if (!all || all.length === 0) return null;
    const headers = all[0].map(h => h == null ? '' : String(h));
    // Stringify + pad each row to header width
    const rows = all.slice(1).map(row => {
      const out = new Array(headers.length).fill('');
      for (let i = 0; i < row.length && i < headers.length; i++) {
        const v = row[i];
        out[i] = v == null ? '' : String(v);
      }
      return out;
    });
    return {
      file,
      info: {
        delimiter: '',
        encoding: 'utf-8',
        hasBom: false,
        lineEnding: '\n',
        sheetName: firstSheetName,
      },
      headers,
      rows,
    };
  }

  // ============================================================
  // Rendering
  // ============================================================

  function renderFileList() {
    const list = document.getElementById('file-list');
    list.innerHTML = '';
    for (let i = 0; i < stagedFiles.length; i++) {
      const f = stagedFiles[i];
      const li = document.createElement('li');
      // For XLSX, also surface the sheet name (only first sheet is read by default).
      const sheetTag = (f.info && f.info.sheetName)
        ? ` · sheet: <code>${escapeHtml(f.info.sheetName)}</code>`
        : '';
      li.innerHTML = `<span class="file-name">${escapeHtml(f.file.name)}</span>` +
                     `<span class="file-meta">${f.headers.length} cols · ${f.rows.length} rows${sheetTag}</span>`;
      const btn = document.createElement('button');
      btn.className = 'remove';
      btn.textContent = '×';
      btn.title = 'Remove file';
      btn.addEventListener('click', () => {
        stagedFiles.splice(i, 1);
        renderFileList();
        updateMergeButton();
      });
      li.appendChild(btn);
      list.appendChild(li);
    }
  }

  function renderReconciliation(groups) {
    const container = document.getElementById('reconciliation');
    container.innerHTML = '';
    const details = document.createElement('details');
    details.open = true;
    const summary = document.createElement('summary');
    const totalCols = Object.keys(groups).length;
    const mergedGroups = Object.values(groups).filter(g => g.length > 1).length;
    summary.textContent = `Header reconciliation (${totalCols} columns, ${mergedGroups} merged)`;
    details.appendChild(summary);
    const ul = document.createElement('ul');
    for (const [canonical, originals] of Object.entries(groups)) {
      const li = document.createElement('li');
      if (originals.length === 1) {
        li.innerHTML = `<code>${escapeHtml(originals[0])}</code>`;
      } else {
        li.innerHTML = originals.map(o => `<code>${escapeHtml(o)}</code>`).join(' + ');
        li.innerHTML += ` → <code>${escapeHtml(canonical)}</code>`;
      }
      ul.appendChild(li);
    }
    details.appendChild(ul);
    container.appendChild(details);
  }

  function renderPreview(result) {
    const previewSection = document.getElementById('step-preview');
    previewSection.hidden = false;

    // Summary
    const summary = document.getElementById('summary');
    summary.innerHTML = `
      <strong>${result.rows.length}</strong> rows merged from
      <strong>${stagedFiles.length}</strong> files.
      ${result.rowErrors.length > 0 ? `<span style="color: var(--danger)">${result.rowErrors.length} row error(s).</span>` : ''}
      ${result.fileErrors.length > 0 ? `<span style="color: var(--danger)">${result.fileErrors.length} file warning(s).</span>` : ''}
    `;

    renderReconciliation(lastMergeResult.groups);

    // Preview table (first 100 rows)
    const table = document.getElementById('preview-table');
    table.innerHTML = '';
    const thead = document.createElement('thead');
    const tr = document.createElement('tr');
    for (const col of result.columns) {
      const th = document.createElement('th');
      th.textContent = col;
      tr.appendChild(th);
    }
    thead.appendChild(tr);
    table.appendChild(thead);
    const tbody = document.createElement('tbody');
    const displayRows = result.rows.slice(0, 100);
    for (const row of displayRows) {
      const tr = document.createElement('tr');
      for (const cell of row) {
        const td = document.createElement('td');
        td.textContent = cell;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
    if (result.rows.length > 100) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = result.columns.length;
      td.style.textAlign = 'center';
      td.style.color = 'var(--text-muted)';
      td.textContent = `… ${result.rows.length - 100} more rows in download`;
      tr.appendChild(td);
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);

    // Error table
    const errorDetails = document.getElementById('error-details');
    const errorCount = document.getElementById('error-count');
    const errorTable = document.getElementById('error-table');
    errorTable.innerHTML = '';
    if (result.rowErrors.length > 0) {
      errorDetails.hidden = false;
      errorCount.textContent = String(result.rowErrors.length);
      const ethead = document.createElement('thead');
      const tr = document.createElement('tr');
      for (const h of ['source', 'row', 'message', 'data']) {
        const th = document.createElement('th');
        th.textContent = h;
        tr.appendChild(th);
      }
      ethead.appendChild(tr);
      errorTable.appendChild(ethead);
      const etbody = document.createElement('tbody');
      for (const err of result.rowErrors.slice(0, 50)) {
        const tr = document.createElement('tr');
        tr.appendChild(makeCell(err.source));
        tr.appendChild(makeCell(String(err.rowNumber)));
        tr.appendChild(makeCell(err.message));
        tr.appendChild(makeCell(JSON.stringify(err.data)));
        etbody.appendChild(tr);
      }
      errorTable.appendChild(etbody);
    } else {
      errorDetails.hidden = true;
    }
  }

  function makeCell(text) {
    const td = document.createElement('td');
    td.textContent = text;
    return td;
  }

  function escapeHtml(s) {
    return s.replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
  }

  // ============================================================
  // Download
  // ============================================================

  function downloadMerged() {
    if (!lastMergeResult) return;
    const { columns, rows } = lastMergeResult;
    // CSV-encode with minimal quoting (Papa.unparse handles quoting correctly).
    const csv = Papa.unparse({ fields: columns, data: rows });
    // UTF-8 BOM for Excel
    const bom = '\uFEFF';
    const blob = new Blob([bom + csv], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'merged.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  // ============================================================
  // UI wiring
  // ============================================================

  function updateMergeButton() {
    const btn = document.getElementById('merge-btn');
    btn.disabled = stagedFiles.length === 0;
  }

  async function addFiles(fileList) {
    // Show a loading spinner so users know parsing is happening
    // (especially for large XLSX workbooks where SheetJS can take a moment).
    const dz = document.getElementById('dropzone');
    const dzInstructions = dz ? dz.querySelector('.dz-instructions') : null;
    const originalText = dzInstructions ? dzInstructions.textContent : '';
    if (dzInstructions) dzInstructions.textContent = `Parsing ${fileList.length} file(s)...`;
    try {
      for (const file of fileList) {
        const parsed = await readFile(file);
        if (parsed) stagedFiles.push(parsed);
      }
    } finally {
      if (dzInstructions) dzInstructions.textContent = originalText || 'Drop CSV/XLSX files here, or browse';
    }
    renderFileList();
    updateMergeButton();
  }

  function doMerge() {
    const sourceCol = document.getElementById('source-col').value || 'Source file';
    const threshold = parseFloat(document.getElementById('threshold').value);
    const result = merge(stagedFiles, sourceCol, threshold);
    // Stash the groups for the reconciliation view
    const { canonicalOrder, groups } = reconcileHeaders(
      stagedFiles.map(f => f.headers), threshold
    );
    lastMergeResult = { ...result, groups, canonicalOrder };
    renderPreview(result);
    document.getElementById('download-btn').disabled = false;
    document.getElementById('step-preview').scrollIntoView({ behavior: 'smooth' });
  }

  function reset() {
    stagedFiles = [];
    lastMergeResult = null;
    renderFileList();
    updateMergeButton();
    document.getElementById('download-btn').disabled = true;
    document.getElementById('step-preview').hidden = true;
  }

  // ============================================================
  // Init
  // ============================================================

  document.addEventListener('DOMContentLoaded', () => {
    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('file-input');

    // Click to pick
    dropzone.addEventListener('click', (e) => {
      if (e.target.tagName !== 'LABEL') fileInput.click();
    });

    fileInput.addEventListener('change', async (e) => {
      const files = Array.from(e.target.files);
      // Reset value AFTER capturing the list, so async addFiles can iterate.
      e.target.value = '';
      await addFiles(files);
    });

    // Drag and drop
    ['dragenter', 'dragover'].forEach(evt => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.add('drag-over');
      });
    });
    ['dragleave', 'drop'].forEach(evt => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.remove('drag-over');
      });
    });
    dropzone.addEventListener('drop', (e) => {
      if (e.dataTransfer && e.dataTransfer.files) {
        addFiles(e.dataTransfer.files);
      }
    });

    // Threshold slider live label
    const thresholdSlider = document.getElementById('threshold');
    const thresholdValue = document.getElementById('threshold-value');
    thresholdSlider.addEventListener('input', () => {
      thresholdValue.textContent = thresholdSlider.value;
    });

    // Buttons
    document.getElementById('merge-btn').addEventListener('click', doMerge);
    document.getElementById('download-btn').addEventListener('click', downloadMerged);
    document.getElementById('reset-btn').addEventListener('click', reset);
  });
})();
