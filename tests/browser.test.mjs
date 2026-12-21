import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

async function loadModule(path) {
  const source = await readFile(new URL(path, import.meta.url), 'utf8');
  return import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
}
const core = await loadModule('../docs/core.js');
const {parseDelimited} = await loadModule('../docs/import.js');

const cell = v => ({v: String(v), numeric:false, id:'', formula:false, error:false});
function table(fields, values) {
  const map = Object.fromEntries(fields.map((field, i) => [field, i]));
  const rows = values.map((record, i) => ({
    n: i + 2,
    cells: fields.map(field => cell(record[field] ?? ''))
  }));
  return {map, rows};
}

test('empty tables yield no records', () => {
  assert.deepEqual(core.reconcileSingle([], 1, {}, 'pt'), []);
  assert.deepEqual(core.reconcilePair([], 1, {}, [], 1, {}, 'pt'), []);
});

test('quantity alone reports missing cost and total', () => {
  const {rows, map} = table(['sku','quantity'], [{sku:'001', quantity:'4'}]);
  const [record] = core.reconcileSingle(rows, 1, map, 'pt');
  assert.equal(record.quantity, 4n * core.SCALE);
  assert.equal(record.unit, null);
  assert.equal(record.total, null);
  assert.ok(record.issues.has('Custo unitário ausente ou inválido'));
  assert.ok(record.issues.has('Total ausente ou inválido'));
});

test('calculated totals round half up to cents', () => {
  const {rows, map} = table(['sku','quantity','unit'], [
    {sku:'001', quantity:'1', unit:'1,005'},
    {sku:'002', quantity:'3', unit:'0,335'}
  ]);
  const records = core.reconcileSingle(rows, 1, map, 'pt');
  assert.deepEqual(records.map(r => r.total), [101n, 101n]);
  assert.ok(records.every(r => r.issues.size === 0));
});

test('leading zero identifiers survive reconciliation and CSV', () => {
  const {rows, map} = table(['sku','quantity','total'], [{sku:'000123', quantity:'2', total:'10,00'}]);
  const records = core.reconcileSingle(rows, 1, map, 'pt');
  assert.equal(records[0].sku, '000123');
  assert.equal(core.displayNumber(records[0].unit), '5');
  const csv = core.exportCsv(records, false).replace(/^\uFEFF/, '');
  assert.equal(parseDelimited(csv, ';')[1].cells[1].v, '000123');
});

test('CSV export neutralizes formula-like text', () => {
  const {rows, map} = table(['sku','description','quantity','unit'], [
    {sku:'=1+1', description:'  @SUM(A1)', quantity:'1', unit:'2'}
  ]);
  const records = core.reconcileSingle(rows, 1, map, 'pt');
  const csv = core.exportCsv(records, false).replace(/^\uFEFF/, '');
  const exported = parseDelimited(csv, ';')[1].cells;
  assert.equal(exported[1].v, "'=1+1");
  assert.equal(exported[2].v, "'@SUM(A1)");
});

test('shared invoice key and SKU flag combined quantity above converted invoice capacity', () => {
  const inv = table(['seq','sku','quantity','unit','total','invoiceKey'], [
    {seq:'1', sku:'0001', quantity:'6', unit:'1', total:'6', invoiceKey:'000123'},
    {seq:'2', sku:'0001', quantity:'6', unit:'1', total:'6', invoiceKey:'000123'},
    {seq:'3', sku:'0002', quantity:'6', unit:'1', total:'6', invoiceKey:'000123'}
  ]);
  const mem = table(['seq','base','increase','decrease','final','value','invoiceQty','conversion','cost','documented'], [
    {seq:'1', base:'6', final:'6', value:'10', invoiceQty:'10', conversion:'1', cost:'1', documented:'100'},
    {seq:'2', base:'6', final:'6', value:'10', invoiceQty:'10', conversion:'1', cost:'1', documented:'100'},
    {seq:'3', base:'6', final:'6', value:'10', invoiceQty:'10', conversion:'1', cost:'1', documented:'100'}
  ]);
  const records = core.reconcilePair(inv.rows, 1, inv.map, mem.rows, 1, mem.map, 'pt');
  const alert = 'Chave e código repetidos acima da quantidade da nota convertida, conferir nItem';
  assert.ok(records[0].issues.has(alert));
  assert.ok(records[1].issues.has(alert));
  assert.ok(!records[2].issues.has(alert));
});

test('CSV parser handles delimiters, escaped quotes, multiline cells and CRLF', () => {
  const rows = parseDelimited('Código;Descrição\r\n001;"Texto; ""citado""\nsegunda linha"\r\n', ';');
  assert.equal(rows.length, 2);
  assert.equal(rows[1].cells[0].v, '001');
  assert.equal(rows[1].cells[1].v, 'Texto; "citado"\nsegunda linha');
  assert.throws(() => parseDelimited('a;"sem fechamento', ';'), /aspas/);
});

test('numeric XLSX caches beyond internal scale are rounded', () => {
  assert.equal(core.numberOf({v:'2.5986274509803922', numeric:true}), 2598627450980n);
});
