import {openFile,columnName} from './import.js';
import {INVENTORY,MEMORY,SINGLE,normalize,suggest,reconcileSingle,reconcilePair,exportCsv,displayNumber,displayMoney} from './core.js';
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const x = document.createElement(tag); if (text != null) x.textContent = text; if (cls) x.className = cls; return x; };
const option = (label,value) => { const x=el('option',label); x.value=String(value); return x; };
let book=null, configs=[], records=[], page=0, activeFile='', generation=0, mode='single', locale='pt';
const PAGE=50;
function notice(message='',error=false) { $('notice').textContent=message; $('notice').className=error?'error':''; }
function reset() {
  generation++; book=null; configs=[]; records=[]; activeFile=''; page=0;
  $('file').value=''; $('mappingPanel').hidden=true; $('resultPanel').hidden=true;
  $('sources').replaceChildren(); notice();
}
function detectHeader(rows,fields,preferred) {
  if (preferred && rows.some(r=>r.n===5)) return 5;
  let best=rows[0]?.n || 1, score=-1;
  for (const r of rows.slice(0,30)) {
    const m=suggest(rows,r.n,fields);
    if (Object.keys(m).length>score) { best=r.n; score=Object.keys(m).length; }
  }
  return best;
}
function sheetIndices() {
  const names=book.sheets.map(s=>normalize(s.name));
  const inv=names.findIndex(n=>n.includes('inventario'));
  const mem=names.findIndex(n=>n.includes('memoria') && n.includes('calculo'));
  return {inv:inv>=0?inv:0,mem:mem>=0?mem:(inv===0?1:0),profile:inv>=0&&mem>=0&&inv!==mem};
}
async function loadFile(file) {
  if (!file) return;
  reset(); const token=generation;
  notice('Lendo arquivo neste navegador…');
  try {
    const loaded=await openFile(file);
    if (token!==generation) return;
    book=loaded; activeFile=file.name;
    const {profile}=sheetIndices();
    $('mode').value=profile?'paired':'single';
    $('mode').querySelector('[value="paired"]').disabled=book.sheets.length<2;
    $('fileInfo').textContent=activeFile+' · '+book.sheets.length+' planilha(s) disponível(is). Confira as colunas antes de continuar.';
    $('mappingPanel').hidden=false;
    await setup();
    notice();
  } catch (e) { if (token===generation) { notice(e.message || 'Não foi possível ler o arquivo.',true); $('mappingPanel').hidden=true; } }
}
function field(label, control) { const l=el('label',null,'field'); l.append(el('span',label),control); return l; }
async function setup() {
  if (!book) return;
  $('resultPanel').hidden=true; records=[];
  mode=$('mode').value;
  const {inv,mem,profile}=sheetIndices();
  const definitions=mode==='paired'?
    [{title:'Inventário',fields:INVENTORY,index:inv},{title:'Memória de cálculo',fields:MEMORY,index:mem}]:
    [{title:'Tabela de estoque',fields:SINGLE,index:inv}];
  configs=definitions.map(d=>({...d,rows:[],header:1,map:{},fixed:profile && mode==='paired'}));
  const controls=el('div',null,'grid');
  const numeric=el('select'); numeric.append(option('Português (1.234,56)','pt'),option('Inglês (1,234.56)','en')); numeric.value=locale;
  numeric.addEventListener('change',()=>{locale=numeric.value;$('resultPanel').hidden=true;});
  controls.append(field('Separadores em células de texto',numeric));
  $('sources').replaceChildren(controls);
  for (let i=0;i<configs.length;i++) {
    const c=configs[i], section=el('section',null,'source'); c.section=section;
    $('sources').append(section);
    await loadSource(i,c.index);
  }
}
async function loadSource(i,index) {
  const c=configs[i], section=c.section, currentBook=book;
  section.replaceChildren(el('h3',c.title));
  const sheet=el('select');
  book.sheets.forEach((s,j)=>sheet.append(option(s.name,j)));
  sheet.value=String(index);
  sheet.addEventListener('change',async()=>{
    try {await loadSource(i,Number(sheet.value));} catch(e){notice(e.message,true);}
  });
  section.append(field('Planilha',sheet));
  c.index=index;
  try {
    $('run').disabled=true;
    const rows=await currentBook.readSheet(index);
    if (currentBook!==book || configs[i]!==c || c.index!==index) return;
    c.rows=rows;
    c.header=detectHeader(rows,c.fields,c.fixed);
    c.map=suggest(rows,c.header,c.fields,c.fixed);
    const header=el('input'); header.type='number'; header.min='1'; header.max='1048576'; header.value=String(c.header);
    header.addEventListener('change',()=>{
      const n=Number(header.value);
      if (!Number.isInteger(n) || !rows.some(r=>r.n===n)) {notice('Informe uma linha de cabeçalho existente.',true);return;}
      c.header=n; c.map=suggest(rows,n,c.fields,false); renderMapping(c,details); notice(); $('resultPanel').hidden=true;
    });
    section.append(field('Linha do cabeçalho',header));
    const details=el('div'); section.append(details); renderMapping(c,details);
  } catch(e) { c.rows=[]; throw e; }
  finally { if (configs.every(x=>x.rows.length)) $('run').disabled=false; }
}
function renderMapping(c,container) {
  container.replaceChildren();
  const row=c.rows.find(r=>r.n===c.header);
  if (!row) return;
  const grid=el('div',null,'grid');
  for (const [key,label] of c.fields) {
    const select=el('select'); select.append(option('Não associada',''));
    for (let i=0;i<row.cells.length;i++) {
      const v=row.cells[i]?.v;
      select.append(option(columnName(i)+' · '+(v || 'Sem título'),i));
    }
    select.value=c.map[key]==null?'':String(c.map[key]);
    select.addEventListener('change',()=>{if(select.value==='') delete c.map[key]; else c.map[key]=Number(select.value); $('resultPanel').hidden=true;});
    grid.append(field(label,select));
  }
  container.append(grid);
  const preview=el('div',null,'table-wrap preview'), table=el('table'), head=el('thead'), tr=el('tr');
  tr.append(el('th','Linha'));
  for(let i=0;i<row.cells.length;i++) tr.append(el('th',columnName(i)+' · '+(row.cells[i]?.v || 'Sem título')));
  head.append(tr); table.append(head);
  const body=el('tbody');
  for (const r of c.rows.filter(r=>r.n>c.header).slice(0,5)) {
    const line=el('tr'); line.append(el('td',r.n));
    for(let i=0;i<row.cells.length;i++) line.append(el('td',r.cells[i]?.v ?? ''));
    body.append(line);
  }
  table.append(body); preview.append(table);
  container.append(el('p','Prévia das primeiras linhas após o cabeçalho','hint'),preview);
}
function run() {
  notice();
  const required=mode==='paired'?[['seq','sku','quantity','unit','total'],['seq','base','final','value','invoiceQty','conversion','cost']]:[['sku','quantity']];
  for(let i=0;i<configs.length;i++) {
    const c=configs[i];
    if(!c.rows.length || required[i].some(k=>c.map[k]==null)) {notice('Associe todas as colunas necessárias antes de conferir.',true);return;}
    const values=Object.values(c.map);
    if(new Set(values).size!==values.length) {notice('Cada coluna deve corresponder a apenas um campo.',true);return;}
  }
  if (mode==='single' && configs[0].map.unit==null && configs[0].map.total==null) {
    notice('Associe o custo unitário ou o valor total.',true);return;
  }
  try {
    records=mode==='paired'?reconcilePair(configs[0].rows,configs[0].header,configs[0].map,configs[1].rows,configs[1].header,configs[1].map,locale):
      reconcileSingle(configs[0].rows,configs[0].header,configs[0].map,locale);
    page=0; $('filter').value='all'; renderResults(); $('resultPanel').hidden=false;
    $('resultPanel').scrollIntoView({behavior:'smooth',block:'start'});
  } catch(e) { notice(e.message || 'Falha na conferência.',true); }
}
function renderResults() {
  const pending=records.filter(r=>r.issues.size), total=records.reduce((sum,r)=>sum+(r.total || 0n),0n);
  const missing=records.filter(r=>r.total==null).length;
  $('stats').replaceChildren();
  for(const [label,value] of [['Registros',records.length],['Com pendências',pending.length],['Total informado válido',displayMoney(total)]]) {
    const stat=el('div',null,'stat'); stat.append(el('strong',value),el('span',label)); $('stats').append(stat);
  }
  const title = mode==='paired' ? configs[0].rows.find(r=>r.n===1)?.cells[0]?.v || '' : '';
  const date = /invent[aá]rio.*?\b(\d{2}\/\d{2}\/\d{4})\b/i.exec(title)?.[1];
  $('resultNote').textContent=(date?'Data indicada no título do inventário, a confirmar, '+date+'. Confira separadamente a data de fechamento. ':'')+(missing?missing+' registro(s) sem total válido foram excluídos da soma. ':'')+
    (mode==='paired'?'A conferência é aritmética. A ligação usa a sequência. A comparação com o total auxiliar depende da compatibilidade das unidades e do período. Fórmulas usam os resultados salvos na planilha.':'Conferência de quantidade, custo unitário e total. Fórmulas usam os resultados salvos na planilha.');
  const groups=new Map();
  for(const r of pending) for(const reason of r.issues) groups.set(reason,(groups.get(reason)||0)+1);
  $('groups').replaceChildren();
  if (!groups.size) $('groups').append(el('p','Nenhuma pendência identificada.'));
  for(const [reason,count] of [...groups].sort((a,b)=>b[1]-a[1])) {
    const g=el('div',null,'group'); g.append(el('span',reason),el('strong',count)); $('groups').append(g);
  }
  $('exportIssues').disabled=!pending.length;
  renderPage();
}
function renderPage() {
  const list=$('filter').value==='issues'?records.filter(r=>r.issues.size):records;
  const pages=Math.max(1,Math.ceil(list.length/PAGE)); page=Math.max(0,Math.min(page,pages-1));
  $('resultRows').replaceChildren();
  for(const r of list.slice(page*PAGE,(page+1)*PAGE)) {
    const tr=el('tr');
    for(const v of [r.ref,r.sku,r.description,displayNumber(r.quantity),displayMoney(r.total),r.issues.size?[...r.issues].join(' · '):'Conferido']) tr.append(el('td',v));
    $('resultRows').append(tr);
  }
  $('pageInfo').textContent='Página '+(page+1)+' de '+pages;
  $('prev').disabled=page===0; $('next').disabled=page>=pages-1;
}
function download(onlyIssues) {
  const selected=onlyIssues?records.filter(r=>r.issues.size):records;
  const blob=new Blob([exportCsv(selected,mode==='paired')],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob), a=el('a');
  a.href=url; a.download=onlyIssues?'pendencias-estoque.csv':'conferencia-estoque.csv'; document.body.append(a); a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
}
$('file').addEventListener('change',e=>loadFile(e.target.files[0]));
for(const event of ['dragenter','dragover']) $('drop').addEventListener(event,e=>{e.preventDefault();$('drop').classList.add('drag');});
for(const event of ['dragleave','drop']) $('drop').addEventListener(event,e=>{e.preventDefault();$('drop').classList.remove('drag');});
$('drop').addEventListener('drop',e=>loadFile(e.dataTransfer.files[0]));
$('mode').addEventListener('change',()=>setup().catch(e=>notice(e.message,true)));
$('reset').addEventListener('click',reset);
$('run').addEventListener('click',run);
$('filter').addEventListener('change',()=>{page=0;renderPage();});
$('prev').addEventListener('click',()=>{page--;renderPage();});
$('next').addEventListener('click',()=>{page++;renderPage();});
$('exportAll').addEventListener('click',()=>download(false));
$('exportIssues').addEventListener('click',()=>download(true));
