const MAX_FILE = 25 * 1024 * 1024;
const MAX_ENTRY = 48 * 1024 * 1024;
const MAX_ROWS = 60000;
const MAX_COLS = 256;
const decoder = new TextDecoder('utf-8');
function fail(message) { throw new Error(message); }
function xml(text) {
  if (/<!DOCTYPE|<!ENTITY/i.test(text)) fail('XML com declarações não suportadas.');
  const doc = new DOMParser().parseFromString(text, 'application/xml');
  if (doc.getElementsByTagName('parsererror').length) fail('XML inválido na pasta de trabalho.');
  return doc;
}
function elements(node, name) { return Array.from(node.getElementsByTagNameNS('*', name)); }
function first(node, name) { return elements(node, name)[0]; }
function safePath(base, target) {
  if (/^[a-z]+:|[?#\\]/i.test(target)) fail('Referência externa ou inválida.');
  const parts = (target.startsWith('/') ? target.slice(1) : base + target).split('/');
  const out = [];
  for (const p of parts) {
    if (!p || p === '.') continue;
    if (p === '..') { if (!out.length) fail('Caminho inválido.'); out.pop(); }
    else out.push(p);
  }
  return out.join('/');
}
class Zip {
  constructor(buffer) {
    this.bytes = new Uint8Array(buffer);
    this.view = new DataView(buffer);
    this.entries = new Map();
    const v = this.view, n = buffer.byteLength;
    let end = -1;
    for (let i = n - 22; i >= Math.max(0, n - 65557); i--) {
      if (v.getUint32(i, true) === 0x06054b50 && i + 22 + v.getUint16(i + 20, true) === n) { end = i; break; }
    }
    if (end < 0) fail('Arquivo XLSX inválido ou compactação não suportada.');
    const count = v.getUint16(end + 10, true);
    if (v.getUint16(end + 4, true) || v.getUint16(end + 6, true) || count === 65535 || count > 10000) fail('Arquivo ZIP multipartes ou ZIP64 não suportado.');
    let p = v.getUint32(end + 16, true), total = 0;
    for (let i = 0; i < count; i++) {
      if (p + 46 > end || v.getUint32(p, true) !== 0x02014b50) fail('Diretório ZIP inválido.');
      const flags = v.getUint16(p + 8, true), method = v.getUint16(p + 10, true);
      const packed = v.getUint32(p + 20, true), size = v.getUint32(p + 24, true);
      const nameLen = v.getUint16(p + 28, true), extra = v.getUint16(p + 30, true), comment = v.getUint16(p + 32, true);
      const offset = v.getUint32(p + 42, true);
      if (p + 46 + nameLen + extra + comment > end) fail('Diretório ZIP incompleto.');
      const name = decoder.decode(this.bytes.subarray(p + 46, p + 46 + nameLen));
      total += size;
      if (size > MAX_ENTRY || total > 120 * 1024 * 1024 || flags & 1) fail('Pasta de trabalho muito grande ou criptografada.');
      if (this.entries.has(name)) fail('Entradas duplicadas na pasta de trabalho.');
      this.entries.set(name, { method, packed, size, offset });
      p += 46 + nameLen + extra + comment;
    }
  }
  async read(name, optional = false) {
    const e = this.entries.get(name);
    if (!e) { if (optional) return ''; fail('Parte ausente na pasta de trabalho: ' + name); }
    const v = this.view, p = e.offset;
    if (p + 30 > v.byteLength || v.getUint32(p, true) !== 0x04034b50) fail('Entrada ZIP inválida.');
    const start = p + 30 + v.getUint16(p + 26, true) + v.getUint16(p + 28, true);
    if (start + e.packed > v.byteLength) fail('Entrada ZIP incompleta.');
    const raw = this.bytes.subarray(start, start + e.packed);
    if (e.method === 0) {
      if (raw.length !== e.size) fail('Tamanho ZIP inválido.');
      return decoder.decode(raw);
    }
    if (e.method !== 8 || typeof DecompressionStream === 'undefined') fail('Seu navegador não suporta esta compactação. Use um navegador atualizado ou CSV.');
    let stream;
    try { stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate-raw')); }
    catch { fail('Seu navegador não suporta XLSX compactado. Use um navegador atualizado ou CSV.'); }
    const reader = stream.getReader(), chunks = [];
    let length = 0;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > e.size || length > MAX_ENTRY) { await reader.cancel(); fail('Entrada compactada excede o tamanho declarado.'); }
      chunks.push(value);
    }
    if (length !== e.size) fail('Tamanho descompactado inválido.');
    const out = new Uint8Array(length);
    let pos = 0;
    for (const chunk of chunks) { out.set(chunk, pos); pos += chunk.length; }
    return decoder.decode(out);
  }
}
function colIndex(ref) {
  const match = /^([A-Z]+)[1-9][0-9]*$/i.exec(ref || '');
  if (!match) return -1;
  let n = 0;
  for (const c of match[1].toUpperCase()) { n = n * 26 + c.charCodeAt(0) - 64; if (n > MAX_COLS) return -1; }
  return n - 1;
}
export function columnName(i) {
  let s = '';
  for (i++; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + (i - 1) % 26) + s;
  return s;
}
function richText(node) {
  return elements(node, 't').filter(t => t.parentElement?.localName !== 'rPh').map(t => t.textContent).join('');
}
function expandInteger(raw) {
  const m = /^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(raw);
  if (!m) return raw;
  const exp = Number(m[4] || 0);
  if (Math.abs(exp) > 100 || m[2].length > 100) return raw;
  const digits = m[2] + (m[3] || ''), point = m[2].length + exp;
  if (point <= 0) return /^0+$/.test(digits) ? '0' : raw;
  const whole = point >= digits.length ? digits.padEnd(point, '0') : digits.slice(0, point);
  const frac = point < digits.length ? digits.slice(point) : '';
  if (/[1-9]/.test(frac)) return raw;
  return (m[1] === '-' ? '-' : '') + whole.replace(/^0+(?=\d)/, '');
}
async function openXlsx(buffer) {
  const zip = new Zip(buffer);
  const workbook = xml(await zip.read('xl/workbook.xml'));
  const rels = xml(await zip.read('xl/_rels/workbook.xml.rels'));
  const links = new Map(elements(rels, 'Relationship').filter(r => r.getAttribute('TargetMode') !== 'External').map(r => [r.getAttribute('Id'), safePath('xl/', r.getAttribute('Target') || '')]));
  const sheets = elements(workbook, 'sheet').map(s => ({
    name: s.getAttribute('name') || 'Planilha',
    path: links.get(s.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'id') || s.getAttribute('r:id')),
    hidden: s.getAttribute('state') === 'hidden' || s.getAttribute('state') === 'veryHidden'
  })).filter(s => s.path && !s.hidden);
  if (!sheets.length) fail('Nenhuma planilha visível encontrada.');
  const sharedXml = await zip.read('xl/sharedStrings.xml', true);
  const shared = sharedXml ? elements(xml(sharedXml), 'si').map(richText) : [];
  const stylesXml = await zip.read('xl/styles.xml', true);
  let formats = [];
  if (stylesXml) {
    const doc = xml(stylesXml), custom = new Map(elements(doc, 'numFmt').map(f => [f.getAttribute('numFmtId'), f.getAttribute('formatCode')]));
    const xfs = first(doc, 'cellXfs');
    formats = xfs ? Array.from(xfs.children).map(x => custom.get(x.getAttribute('numFmtId')) || '') : [];
  }
  const cache = new Map();
  return { sheets: sheets.map(s => ({ name: s.name })), async readSheet(index) {
    if (cache.has(index)) return cache.get(index);
    if (!sheets[index]) fail('Planilha inexistente.');
    const doc = xml(await zip.read(sheets[index].path)), rows = [];
    let count = 0;
    for (const row of elements(doc, 'row')) {
      if (rows.length >= MAX_ROWS) fail('A planilha excede 60.000 linhas.');
      const n = Number(row.getAttribute('r')) || rows.length + 1;
      const cells = [];
      for (const c of elements(row, 'c')) {
        if (++count > 1000000) fail('A planilha excede 1 milhão de células.');
        const idx = colIndex(c.getAttribute('r'));
        if (idx < 0) continue;
        const type = c.getAttribute('t'), raw = first(c, 'v')?.textContent || '';
        const formula = !!first(c, 'f');
        let value = raw, numeric = false, id = '';
        if (type === 's') value = shared[Number(raw)] ?? '';
        else if (type === 'inlineStr') value = richText(c);
        else if (type === 'e') value = '';
        else if (!type || type === 'n') {
          numeric = raw !== '';
          const format = formats[Number(c.getAttribute('s') || 0)] || '';
          const integer = expandInteger(raw);
          if (/^0{2,}$/.test(format) && /^\d+$/.test(integer)) id = integer.padStart(format.length, '0');
        }
        cells[idx] = { v: value, numeric, id, formula, error: type === 'e' || (formula && !raw) };
      }
      if (cells.some(c => c?.v !== '' && c?.v != null || c?.error)) rows.push({ n, cells });
    }
    cache.set(index, rows);
    return rows;
  }};
}
function delimiterOf(text) {
  const counts = new Map([[',', 0], [';', 0], ['\t', 0]]);
  let quoted = false, lines = 0;
  for (let i = 0; i < Math.min(text.length, 20000) && lines < 8; i++) {
    const ch = text[i];
    if (ch === '"') { if (quoted && text[i+1] === '"') i++; else quoted = !quoted; }
    else if (!quoted && counts.has(ch)) counts.set(ch, counts.get(ch) + 1);
    else if (!quoted && ch === '\n') lines++;
  }
  return [...counts].sort((a,b) => b[1] - a[1])[0][0];
}
export function parseDelimited(text, delimiter = delimiterOf(text)) {
  const rows = [];
  let cells = [], value = '', quoted = false, n = 1, rowStart = 1;
  function cell() {
    if (cells.length >= MAX_COLS) fail('A tabela excede 256 colunas.');
    cells.push({ v: value, numeric: false, id: '', formula: false, error: false }); value = '';
  }
  function row() {
    cell();
    if (cells.some(c => c.v !== '')) rows.push({ n: rowStart, cells });
    if (rows.length > MAX_ROWS) fail('A tabela excede 60.000 linhas.');
    cells = []; rowStart = n + 1;
  }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '"' && quoted) {
      if (text[i+1] === '"') { value += '"'; i++; } else quoted = false;
    } else if (ch === '"' && !value) quoted = true;
    else if (!quoted && ch === delimiter) cell();
    else if (!quoted && (ch === '\n' || ch === '\r')) {
      row();
      if (ch === '\r' && text[i+1] === '\n') i++;
      n++; rowStart = n;
    } else { value += ch; if (ch === '\n') n++; }
  }
  if (quoted) fail('CSV com aspas não fechadas.');
  if (value || cells.length) row();
  return rows;
}
export async function openFile(file) {
  if (file.size > MAX_FILE) fail('O arquivo excede 25 MB.');
  const ext = file.name.split('.').pop().toLowerCase();
  const buffer = await file.arrayBuffer();
  if (ext === 'xlsx') return openXlsx(buffer);
  if (!['csv', 'tsv'].includes(ext)) fail('Selecione um arquivo XLSX, CSV ou TSV.');
  let content;
  try { content = new TextDecoder('utf-8', { fatal: true }).decode(buffer); }
  catch { content = new TextDecoder('windows-1252').decode(buffer); }
  content = content.replace(/^\uFEFF/, '');
  const rows = parseDelimited(content, ext === 'tsv' ? '\t' : delimiterOf(content));
  return { sheets: [{ name: file.name }], async readSheet() { return rows; } };
}
