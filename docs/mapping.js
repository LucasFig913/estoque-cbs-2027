import {columnName} from './import.js';
import {INVENTORY, MEMORY, SINGLE, normalize, suggest, reconcileSingle, reconcilePair} from './core.js';

const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const opt = (text, value) => { const node = el('option', text); node.value = String(value); return node; };
const labeled = (text, input) => { const node = el('label', null, 'map-label'); node.append(el('span', text), input); return node; };
const required = {inventory:['seq','sku','quantity','unit','total'], memory:['seq','base','final','value','invoiceQty','conversion','cost'], single:['sku','quantity']};
const definitions = {
  inventory:{title:'Inventário', fields:INVENTORY},
  memory:{title:'Memória de cálculo', fields:MEMORY},
  single:{title:'Tabela de estoque', fields:SINGLE}
};
const isDate = value => {
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value);
  if (!match) return false;
  const [,d,m,y] = match.map(Number), date = new Date(y,m-1,d);
  return date.getFullYear() === y && date.getMonth() === m-1 && date.getDate() === d;
};

function guessHeader(rows, fields, fixed) {
  if (fixed && rows.some(row => row.n === 5)) return 5;
  let best = rows[0]?.n || 1, score = -1;
  for (const row of rows.slice(0,40)) {
    const map = suggest(rows,row.n,fields);
    const count = Object.keys(map).length;
    if (count > score) { score = count; best = row.n; }
  }
  return best;
}

export async function mountMapping(host, book, {filename, onRun, onBack}) {
  if (!host || !book?.sheets?.length) throw new Error('Nenhuma planilha disponível.');
  const names = book.sheets.map(sheet => normalize(sheet.name));
  const inventoryIndex = names.findIndex(name => name.includes('inventario'));
  const memoryIndex = names.findIndex(name => name.includes('memoria') && name.includes('calculo'));
  const recognized = inventoryIndex >= 0 && memoryIndex >= 0 && inventoryIndex !== memoryIndex;
  let mode = recognized ? 'paired' : 'single', locale = 'pt', active = 0;
  let slots = [], generation = 0;
  const saved = new Map();
  const root = el('div', null, 'mapping-workspace');
  const intro = el('div', null, 'map-intro');
  const introCopy = el('div');
  introCopy.append(el('p','Compare as colunas detectadas com os valores da planilha.','map-subtitle'));
  intro.append(introCopy);
  root.append(intro);

  const settings = el('details', null, 'map-settings');
  settings.append(el('summary','Opções da importação'));
  const settingsGrid = el('div',null,'map-settings-grid');
  const modeSelect = el('select'); modeSelect.id = 'mode';
  modeSelect.append(opt('Uma tabela','single'),opt('Inventário e memória','paired'));
  modeSelect.options[1].disabled = book.sheets.length < 2; modeSelect.value = mode;
  const localeSelect = el('select');
  localeSelect.append(opt('Português · 1.234,56','pt'),opt('Inglês · 1,234.56','en'));
  localeSelect.value = locale;
  settingsGrid.append(labeled('Estrutura',modeSelect),labeled('Números em texto',localeSelect));
  settings.append(settingsGrid); root.append(settings);

  const sources = el('div',null,'map-sources'); sources.id = 'sources'; root.append(sources);
  const footer = el('div',null,'map-footer');
  const dateInput = el('input'); dateInput.type = 'text'; dateInput.inputMode = 'numeric';
  dateInput.placeholder = 'dd/mm/aaaa'; dateInput.maxLength = 10;
  const dateField = labeled('Data da posição (opcional)',dateInput); dateField.classList.add('map-date');
  const actions = el('div',null,'map-actions');
  const back = el('button','Voltar','btn btn-secondary'); back.type = 'button';
  back.addEventListener('click',()=>onBack?.());
  const run = el('button','Conferir estoque','btn btn-primary'); run.id = 'run'; run.type = 'button';
  actions.append(back,run); footer.append(dateField,actions);
  const alert = el('div',null,'map-alert'); alert.setAttribute('role','alert'); alert.hidden = true;
  root.append(alert,footer);
  host.replaceChildren(root);

  const changed = () => {
    alert.hidden = true;
    host.dispatchEvent(new CustomEvent('mappingchange',{bubbles:true}));
  };
  const report = message => { alert.textContent = message; alert.hidden = false; };
  dateInput.addEventListener('input',changed);
  localeSelect.addEventListener('change',()=>{locale = localeSelect.value; changed();});

  function fixedFor(slot) {
    return recognized && mode === 'paired' &&
      ((slot.role === 'inventory' && slot.index === inventoryIndex) ||
       (slot.role === 'memory' && slot.index === memoryIndex));
  }
  function cacheKey(role,index) { return role + ':' + index; }
  async function readSlot(slot) {
    const index = slot.index;
    const rows = await book.readSheet(index);
    if (!rows.length) throw new Error('A planilha selecionada está vazia.');
    if (slot.index !== index) return;
    slot.rows = rows;
    const previous = saved.get(cacheKey(slot.role,index));
    if (previous && rows.some(row=>row.n === previous.header)) {
      slot.header = previous.header; slot.map = {...previous.map};
    } else {
      slot.header = guessHeader(rows,slot.fields,fixedFor(slot));
      slot.map = suggest(rows,slot.header,slot.fields,fixedFor(slot) && slot.header === 5);
    }
    saved.set(cacheKey(slot.role,index),{header:slot.header,map:slot.map});
    if (slot.role === 'inventory' && !dateInput.value && !dateInput.dataset.edited) {
      const title = rows.find(row=>row.n === 1)?.cells[0]?.v || '';
      const date = /invent[aá]rio.*?\b(\d{2}\/\d{2}\/\d{4})\b/i.exec(title)?.[1];
      if (date && isDate(date)) dateInput.value = date;
    }
  }
  dateInput.addEventListener('input',()=>{dateInput.dataset.edited = '1';});
  function check() {
    const errors = slots.map(slot=>{
      const messages = [];
      if (!slot.rows?.length) messages.push('Selecione uma planilha com dados.');
      if (required[slot.role].some(key=>slot.map[key] == null)) messages.push('Associe os campos obrigatórios.');
      if (slot.role === 'single' && slot.map.unit == null && slot.map.total == null)
        messages.push('Associe custo unitário ou valor total.');
      const counts = new Map();
      for (const col of Object.values(slot.map)) counts.set(col,(counts.get(col)||0)+1);
      if ([...counts.values()].some(n=>n>1)) messages.push('Uma coluna foi usada mais de uma vez. Escolha uma coluna diferente para cada campo.');
      return messages;
    });
    if (mode === 'paired' && slots[0]?.index === slots[1]?.index) errors[1].push('Escolha duas planilhas diferentes.');
    return errors;
  }
  function validateUI() {
    const errors = check();
    slots.forEach((slot,i)=>{
      if (slot.errorBox) {
        slot.errorBox.textContent = errors[i].join(' ');
        slot.errorBox.hidden = !errors[i].length;
      }
      if (slot.controls) {
        const used = Object.values(slot.map);
        for (const [key,control] of slot.controls) {
          const duplicate = slot.map[key] != null && used.filter(v=>v === slot.map[key]).length > 1;
          const missing = required[slot.role].includes(key) && slot.map[key] == null;
          control.setAttribute('aria-invalid',String(duplicate || missing));
          const message = control.closest('.map-row')?.querySelector('.map-field-error');
          if (message) message.textContent = duplicate ? 'Coluna já associada. Selecione outra.' : missing ? 'Campo obrigatório.' : '';
        }
      }
    });
    run.disabled = errors.some(list=>list.length);
    return errors;
  }
  function renderFields(slot, panel) {
    const row = slot.rows.find(r=>r.n === slot.header);
    const content = el('div',null,'map-field-content');
    const heading = el('div',null,'map-table-head');
    heading.append(el('span','Campo esperado'),el('span','Coluna de origem'),el('span','Exemplos'));
    content.append(heading);
    slot.controls = new Map();
    const dataRows = slot.rows.filter(r=>r.n > slot.header);
    const columnCount = Math.max(row?.cells.length || 0,...dataRows.slice(0,10).map(r=>r.cells.length));
    for (const [key,label] of slot.fields) {
      const line = el('div',null,'map-row');
      const labelBox = el('div',null,'map-field-name');
      labelBox.append(el('strong',label));
      if (required[slot.role].includes(key)) labelBox.append(el('small','Obrigatório','map-required'));
      const select = el('select'); select.setAttribute('aria-label',label + ' · coluna de origem');
      select.append(opt('Não associada',''));
      for (let i=0;i<columnCount;i++)
        select.append(opt(columnName(i) + ' · ' + (row?.cells[i]?.v || 'Sem título'),i));
      select.value = slot.map[key] == null ? '' : String(slot.map[key]);
      const controlBox = el('div',null,'map-control');
      const error = el('small',null,'map-field-error'); controlBox.append(select,error);
      const samples = el('div',null,'map-samples');
      const preview = () => {
        const col = slot.map[key];
        const values = col == null ? [] : dataRows.map(r=>String(r.cells[col]?.v ?? '').trim()).filter(Boolean).slice(0,3);
        samples.replaceChildren();
        if (!values.length) samples.append(el('span','—','map-empty'));
        else values.forEach(value=>{const x=el('span',value); x.title=value; samples.append(x);});
      };
      preview();
      select.addEventListener('change',()=>{
        if (select.value === '') delete slot.map[key]; else slot.map[key] = Number(select.value);
        preview(); changed(); validateUI();
      });
      slot.controls.set(key,select);
      line.append(labelBox,controlBox,samples); content.append(line);
    }
    panel.append(content);
  }
  function showTab(index, focus = false) {
    active = index;
    const tabs = sources.querySelectorAll('[role="tab"]');
    const panels = sources.querySelectorAll('[role="tabpanel"]');
    tabs.forEach((tab,i)=>{tab.setAttribute('aria-selected',String(i===index)); tab.tabIndex = i===index ? 0 : -1;});
    panels.forEach((panel,i)=>{panel.hidden = i!==index;});
    if (focus) tabs[index]?.focus();
  }
  function renderSources() {
    sources.replaceChildren();
    const tabs = el('div',null,'map-tabs'); tabs.setAttribute('role','tablist');
    tabs.setAttribute('aria-label','Planilhas da importação');
    slots.forEach((slot,i)=>{
      const tab = el('button',definitions[slot.role].title,'map-tab');
      tab.type = 'button'; tab.id = 'mapping-tab-'+i; tab.setAttribute('role','tab');
      tab.setAttribute('aria-controls','mapping-sheet-'+i);
      tab.addEventListener('click',()=>showTab(i));
      tab.addEventListener('keydown',event=>{
        let target;
        if (event.key === 'ArrowRight') target = (i+1)%slots.length;
        if (event.key === 'ArrowLeft') target = (i+slots.length-1)%slots.length;
        if (event.key === 'Home') target = 0;
        if (event.key === 'End') target = slots.length-1;
        if (target != null) { event.preventDefault(); showTab(target,true); }
      });
      tabs.append(tab);
    });
    if (slots.length > 1) sources.append(tabs);
    slots.forEach((slot,i)=>{
      const panel = el('section',null,'map-panel');
      panel.id = 'mapping-sheet-'+i;
      if (slots.length > 1) {panel.setAttribute('role','tabpanel'); panel.setAttribute('aria-labelledby','mapping-tab-'+i);}
      const top = el('div',null,'map-panel-top');
      const copy = el('div');
      copy.append(el('h3',definitions[slot.role].title),
        el('p',slot.rows ? 'Cabeçalho na linha '+slot.header+' · '+slot.rows.filter(r=>r.n>slot.header).length+' linhas após o cabeçalho' : 'Carregando planilha…','map-subtitle'));
      const sheet = el('select'); sheet.setAttribute('aria-label','Planilha · '+definitions[slot.role].title);
      book.sheets.forEach((s,j)=>sheet.append(opt(s.name,j))); sheet.value = String(slot.index);
      sheet.addEventListener('change',async()=>{
        const old = slot.index;
        saved.set(cacheKey(slot.role,old),{header:slot.header,map:slot.map});
        slot.index = Number(sheet.value); slot.rows = null; slot.map = {};
        changed(); run.disabled = true; const token = ++slot.request;
        try {
          await readSlot(slot);
          if (token !== slot.request || !slots.includes(slot)) return;
          renderSources();
        } catch (error) {
          if (token !== slot.request || !slots.includes(slot)) return;
          renderSources(); report(error.message || 'Não foi possível ler a planilha.');
        }
      });
      top.append(copy);
      if (book.sheets.length > 1) top.append(labeled('Planilha de origem',sheet));
      panel.append(top);
      if (slot.rows) {
        const details = el('details',null,'map-header-options');
        details.append(el('summary','Ajustar linha do cabeçalho'));
        const header = el('input'); header.type='number'; header.min='1'; header.value=String(slot.header);
        header.addEventListener('change',()=>{
          const n=Number(header.value);
          if (!Number.isInteger(n) || !slot.rows.some(r=>r.n===n)) {
            header.value=String(slot.header); report('Informe uma linha existente na planilha.'); return;
          }
          slot.header=n; slot.map=suggest(slot.rows,n,slot.fields,false);
          saved.set(cacheKey(slot.role,slot.index),{header:n,map:slot.map});
          changed(); renderSources();
          const replacement=sources.querySelector('#mapping-sheet-'+i+' .map-header-options');
          if (replacement) { replacement.open=true; replacement.querySelector('input')?.focus(); }
        });
        details.append(labeled('Número da linha',header)); panel.append(details);
        renderFields(slot,panel);
      }
      slot.errorBox = el('p',null,'map-validation'); slot.errorBox.setAttribute('role','status');
      panel.append(slot.errorBox); sources.append(panel);
    });
    showTab(Math.min(active,slots.length-1)); validateUI();
  }
  async function setup() {
    const token = ++generation;
    const roles = mode === 'paired' ? ['inventory','memory'] : ['single'];
    const indices = mode === 'paired' ? [inventoryIndex >= 0 ? inventoryIndex : 0,
      memoryIndex >= 0 ? memoryIndex : (inventoryIndex === 1 ? 0 : 1)] : [inventoryIndex >= 0 ? inventoryIndex : 0];
    slots = roles.map((role,i)=>({...definitions[role],role,index:indices[i],rows:null,header:1,map:{},request:0}));
    active = 0; run.disabled = true;
    await Promise.all(slots.map(readSlot));
    if (token === generation) renderSources();
  }
  modeSelect.addEventListener('change',async()=>{
    mode = modeSelect.value; changed();
    try { await setup(); } catch(error) { report(error.message || 'Não foi possível ler a planilha.'); run.disabled = true; }
  });
  run.addEventListener('click',()=>{
    const errors = validateUI();
    if (errors.some(list=>list.length)) {
      showTab(errors.findIndex(list=>list.length),true); report('Corrija as associações indicadas antes de continuar.'); return;
    }
    const date = dateInput.value.trim();
    if (date && !isDate(date)) {report('Informe uma data válida no formato dd/mm/aaaa.'); dateInput.focus(); return;}
    try {
      const records = mode === 'paired'
        ? reconcilePair(slots[0].rows,slots[0].header,slots[0].map,slots[1].rows,slots[1].header,slots[1].map,locale)
        : reconcileSingle(slots[0].rows,slots[0].header,slots[0].map,locale);
      alert.hidden = true;
      onRun({records,paired:mode === 'paired',date});
    } catch(error) {report(error.message || 'Não foi possível conferir o estoque.');}
  });
  await setup();
}
