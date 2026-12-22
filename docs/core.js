export const SCALE = 1000000000000n;
export const INVENTORY = [
  ['seq','Sequência'],['sku','Código'],['description','Descrição'],['quantity','Quantidade'],['unit','Custo unitário'],['total','Valor total'],['invoiceKey','Chave da NF-e']
];
export const MEMORY = [
  ['seq','Sequência'],['description','Descrição'],['base','Saldo base'],['increase','Acréscimo'],['decrease','Redução'],['final','Saldo final'],
  ['value','Valor de origem'],['invoiceQty','Quantidade da nota'],['conversion','Conversão'],['cost','Custo unitário'],['documented','Total documentado']
];
export const SINGLE = [
  ['sku','Código'],['description','Descrição'],['quantity','Quantidade'],['unit','Custo unitário'],['total','Valor total']
];
const aliases = {
  seq:['sequencia','seq','item','numero','n'], sku:['codigo','cod','sku','codigo produto','codigo do produto','referencia'],
  description:['descricao','produto','descricao produto','descricao do produto','mercadoria'],
  quantity:['quantidade','qtd','qtde','saldo','estoque','quantidade estoque','quantidade em estoque'],
  unit:['custo unitario','valor unitario','custo','unitario','custo medio','custo medio unitario'],
  total:['valor total','total','custo total','valor estoque','total estoque'],
  base:['base','saldo base','estoque base'], increase:['acrescimo','aumento','entradas'], decrease:['reducao','diminuicao','baixas','saidas'],
  final:['saldo final','quantidade final','estoque final','final'], value:['valor','valor origem','valor de origem','valor nota'],
  invoiceQty:['quantidade nota','qtd nota','quantidade da nota','qtd da nota','quantidade nf','qtd nf'],
  conversion:['conversao','fator conversao','fator de conversao'], cost:['custo unitario','custo','valor unitario'],
  invoiceKey:['chave da nf e','chave nf e','chave da nota'],
  documented:['total documentado','total documento','valor documentado','quantidade documentada']
};
export function normalize(s) { return String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim(); }
export function suggest(rows, header, fields, fixed = false) {
  const row = rows.find(r => r.n === header), map = {}, used = new Set();
  const fixedCols = fields === INVENTORY ? {seq:0,sku:1,description:2,quantity:6,unit:7,total:8,invoiceKey:14} :
    fields === MEMORY ? {seq:0,description:1,base:4,increase:5,decrease:6,final:7,value:9,invoiceQty:10,conversion:11,cost:12,documented:13} : {};
  for (const [key] of fields) {
    const pos = row?.cells.findIndex((c,i) => !used.has(i) && aliases[key]?.includes(normalize(c?.v))) ?? -1;
    if (pos >= 0) { map[key] = pos; used.add(pos); }
  }
  if (fixed) for (const [key] of fields) {
    const pos = fixedCols[key];
    if (map[key] == null && pos != null && !used.has(pos) && row?.cells[pos]) { map[key] = pos; used.add(pos); }
  }
  return map;
}
function power(n) { return 10n ** BigInt(n); }
function roundedDiv(a,b) {
  if (b === 0n) throw new Error('Divisão por zero.');
  const neg = (a < 0n) !== (b < 0n), x = a < 0n ? -a : a, y = b < 0n ? -b : b;
  const z = (x + y / 2n) / y;
  return neg ? -z : z;
}
function canonical(s) {
  const m = /^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(s);
  if (!m) return null;
  const exponent = Number(m[4] || 0), frac = m[3] || '', digits = m[2] + frac;
  if (Math.abs(exponent) > 30 || digits.length > 40) return null;
  const scale = frac.length - exponent, n = BigInt(digits) * (m[1] === '-' ? -1n : 1n);
  if (scale <= 12) return n * power(12 - scale);
  const divisor = power(scale - 12);
  return roundedDiv(n, divisor);
}
export function numberOf(cell, locale = 'pt') {
  if (!cell || cell.error || String(cell.v).trim() === '') return null;
  let s = String(cell.v).trim();
  if (cell.numeric) return canonical(s);
  s = s.replace(/^R\$\s*/i,'').replace(/[\s\u00a0]/g,'');
  if (/^\(.*\)$/.test(s)) s = '-' + s.slice(1,-1);
  const decimal = locale === 'pt' ? ',' : '.', grouping = locale === 'pt' ? '.' : ',';
  const sign = /^[+-]/.test(s) ? s[0] : '';
  if (sign) s = s.slice(1);
  const parts = s.split(decimal);
  if (parts.length > 2 || (parts.length === 2 && !/^\d+$/.test(parts[1]))) return null;
  const whole = parts[0];
  if (!( /^\d+$/.test(whole) || new RegExp('^\\d{1,3}(?:\\' + grouping + '\\d{3})+$').test(whole) )) return null;
  return canonical(sign + whole.split(grouping).join('') + (parts.length === 2 ? '.' + parts[1] : ''));
}
export function decimalString(n, digits = 12, trim = true) {
  if (n == null) return '';
  const neg = n < 0n, a = neg ? -n : n;
  const whole = a / power(digits), frac = (a % power(digits)).toString().padStart(digits,'0');
  const f = trim ? frac.replace(/0+$/,'') : frac;
  return (neg ? '-' : '') + whole + (f ? '.' + f : '');
}
export function moneyString(cents) { return cents == null ? '' : decimalString(cents, 2, false); }
export function displayNumber(n) { return n == null ? '—' : decimalString(n).replace('.',','); }
export function displayMoney(n) {
  if (n == null) return '—';
  const [whole,frac] = moneyString(n).split('.');
  return 'R$ ' + whole.replace(/\B(?=(\d{3})+(?!\d))/g,'.') + ',' + frac;
}
function textOf(c) { return c ? String(c.id || c.v || '').trim() : ''; }
function get(row,map,key) { return map[key] == null ? undefined : row.cells[map[key]]; }
function seqOf(row,map,locale) {
  const n = numberOf(get(row,map,'seq'),locale);
  return n != null && n > 0n && n % SCALE === 0n ? (n / SCALE).toString() : '';
}
function cents(n) { return n == null ? null : roundedDiv(n, SCALE / 100n); }
function totalFor(q,u) { return q == null || u == null ? null : roundedDiv(q * u * 100n, SCALE * SCALE); }
function cellProblems(row,map,issues) {
  for (const [key,col] of Object.entries(map)) {
    if (row.cells[col]?.error) issues.add('Célula com erro ou fórmula sem resultado');
  }
}
function isFooter(row,map) {
  const a = normalize(textOf(get(row,map,'sku'))), b = normalize(textOf(get(row,map,'description')));
  return /^(total|subtotal)( |$)/.test(a) || (!a && /^(total|subtotal)( |$)/.test(b));
}
function near(a,b) { return a != null && b != null && (a > b ? a-b : b-a) <= 10000n; }
function finish(rec) {
  const {quantity,unit,total,issues} = rec;
  if (!rec.sku) issues.add('Código ausente');
  if (quantity == null) issues.add('Quantidade ausente ou inválida');
  if (quantity != null && quantity < 0n) issues.add('Quantidade negativa');
  if (unit == null) issues.add('Custo unitário ausente ou inválido');
  if (unit != null && unit < 0n) issues.add('Custo unitário negativo');
  const calculated = totalFor(quantity,unit);
  if (rec.total == null && calculated != null) rec.total = calculated;
  if (rec.total == null) issues.add('Total ausente ou inválido');
  if (rec.total != null && calculated != null && rec.total !== calculated) issues.add('Total divergente de quantidade × custo');
  rec.calculated = calculated;
  return rec;
}
function baseRecord(row,map,locale) {
  const issues = new Set();
  cellProblems(row,map,issues);
  const sku = textOf(get(row,map,'sku')), description = textOf(get(row,map,'description'));
  const quantity = numberOf(get(row,map,'quantity'),locale), total = cents(numberOf(get(row,map,'total'),locale));
  let unit = numberOf(get(row,map,'unit'),locale);
  if (unit == null && quantity != null && quantity > 0n && total != null)
    unit = roundedDiv(total * SCALE * SCALE, 100n * quantity);
  return {ref:String(row.n),sku,description,quantity,unit,total,reportedTotal:total,calculated:null,issues};
}
function hasItem(row,map,locale) {
  if (isFooter(row,map)) return false;
  if (seqOf(row,map,locale) || textOf(get(row,map,'sku'))) return true;
  return ['quantity','unit','total'].some(k => numberOf(get(row,map,k),locale) != null) && !!textOf(get(row,map,'description'));
}
export function reconcileSingle(rows,header,map,locale) {
  return rows.filter(r => r.n > header && hasItem(r,map,locale)).map(r => finish(baseRecord(r,map,locale)));
}
export function reconcilePair(inventory,ih,im,memory,mh,mm,locale) {
  const mem = new Map(), orphan = [], results = [];
  for (const r of memory.filter(r => r.n > mh)) {
    const seq = seqOf(r,mm,locale);
    if (!seq) continue;
    if (!mem.has(seq)) mem.set(seq,[]);
    mem.get(seq).push(r);
  }
  const inv = inventory.filter(r => r.n > ih && hasItem(r,im,locale));
  const counts = new Map();
  for (const r of inv) { const seq = seqOf(r,im,locale); if (seq) counts.set(seq,(counts.get(seq)||0)+1); }
  const used = new Set(), invoiceGroups = new Map();
  for (const r of inv) {
    const rec = baseRecord(r,im,locale), seq = seqOf(r,im,locale);
    rec.ref = seq || 'Linha ' + r.n;
    rec.invoiceKey = textOf(get(r,im,'invoiceKey'));
    if (!seq) rec.issues.add('Sequência ausente ou inválida');
    if (seq && counts.get(seq) > 1) rec.issues.add('Sequência duplicada no inventário');
    const matches = mem.get(seq) || [];
    if (!matches.length) rec.issues.add('Memória sem correspondência');
    else if (matches.length > 1) { rec.issues.add('Sequência duplicada na memória'); used.add(seq); }
    else {
      used.add(seq);
      const m = matches[0]; cellProblems(m,mm,rec.issues);
      const read = key => numberOf(get(m,mm,key),locale);
      const base = read('base'), inc = read('increase'), dec = read('decrease'), final = read('final');
      const value = read('value'), invoice = read('invoiceQty'), conv = read('conversion'), cost = read('cost'), documented = read('documented');
      for (const key of ['increase','decrease']) {
        if (textOf(get(m,mm,key)) && read(key) == null) rec.issues.add('Movimento da memória inválido');
      }
      if (base == null) rec.issues.add('Saldo da memória ausente ou inválido');
      else {
        const expected = base + (inc || 0n) - (dec || 0n);
        if (final != null && !near(final,expected)) rec.issues.add('Saldo final divergente na memória');
        if (rec.quantity != null && !near(rec.quantity,expected)) rec.issues.add('Quantidade divergente da memória');
        rec.quantity = expected;
      }
      if (value == null || invoice == null || conv == null || invoice === 0n || conv === 0n)
        rec.issues.add('Base do custo da memória inválida');
      else {
        const expected = roundedDiv(value * SCALE * SCALE, invoice * conv);
        if (cost != null && !near(cost,expected)) {
          rec.issues.add('Custo divergente da memória');
          if (!get(m,mm,'cost')?.formula) rec.issues.add('Custo manual divergente na memória');
        }
        if (rec.unit != null && !near(rec.unit,expected)) rec.issues.add('Custo divergente do inventário');
        rec.unit = expected;
      }
      if (rec.quantity != null && invoice != null && conv != null && rec.quantity * SCALE > invoice * conv)
        rec.issues.add('Quantidade superior à nota convertida');
      if (rec.invoiceKey && rec.sku && rec.quantity != null && invoice != null && conv != null && invoice > 0n && conv > 0n) {
        const key = JSON.stringify([rec.invoiceKey,rec.sku]);
        if (!invoiceGroups.has(key)) invoiceGroups.set(key,[]);
        invoiceGroups.get(key).push({rec,capacity:roundedDiv(invoice * conv, SCALE)});
      }
      if (documented != null && rec.quantity != null && rec.quantity > documented)
        rec.issues.add('Quantidade acima do total auxiliar, se a unidade for compatível');
    }
    results.push(finish(rec));
  }
  for (const group of invoiceGroups.values()) {
    if (group.length < 2) continue;
    const sum = group.reduce((n,x)=>n+x.rec.quantity,0n);
    if (group.some(x=>sum>x.capacity)) for (const {rec} of group)
      rec.issues.add('Chave e código repetidos acima da quantidade da nota convertida, conferir nItem');
  }
  for (const [seq,rows] of mem) if (!used.has(seq)) for (const r of rows) {
    orphan.push({ref:seq,sku:'',description:textOf(get(r,mm,'description')),quantity:null,unit:null,total:null,calculated:null,issues:new Set(['Inventário sem correspondência'])});
  }
  return results.concat(orphan);
}
export function exportCsv(records, paired) {
  const esc = s => '"' + String(s ?? '').replace(/"/g,'""') + '"';
  const safe = s => /^[\s]*[=+@-]/.test(String(s ?? '')) ? "'" + s : String(s ?? '');
  const numeric = s => String(s ?? '').replace('.',',');
  const lines = [['Referência','Código','Descrição','Quantidade','Custo unitário','Valor total','Valor calculado','Chave da NF-e','Pendências'].map(esc).join(';')];
  for (const r of records) lines.push([
    safe(r.ref),safe(r.sku),safe(r.description),numeric(decimalString(r.quantity)),numeric(decimalString(r.unit)),
    numeric(moneyString(r.total)),numeric(moneyString(r.calculated)),safe(r.invoiceKey),safe([...r.issues].join(' | '))
  ].map(esc).join(';'));
  return '\uFEFF' + lines.join('\r\n');
}
