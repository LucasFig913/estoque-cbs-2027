import {displayNumber, displayMoney, exportCsv, normalize} from './core.js';

const mounts = new WeakMap();
const number = new Intl.NumberFormat('pt-BR');
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = String(text);
  return node;
};
function button(text, cls, action, value) {
  const node = el('button', cls, text);
  node.type = 'button';
  node.dataset.action = action;
  if (value != null) node.dataset.value = String(value);
  return node;
}
function label(text, control, cls) {
  const node = el('label', cls || 'rd-field');
  node.append(el('span', 'rd-label', text), control);
  return node;
}
const columns = [
  ['ref','Referência'],['sku','Código'],['description','Descrição'],
  ['quantity','Quantidade'],['total','Valor total'],['status','Situação']
];
const textValue = value => String(value ?? '');
function compare(a,b,key) {
  if (key === 'status') return Number(a.issues.size > 0) - Number(b.issues.size > 0);
  const x = a[key], y = b[key];
  if (x == null && y == null) return 0;
  if (x == null) return 1;
  if (y == null) return -1;
  if (typeof x === 'bigint' && typeof y === 'bigint') return x < y ? -1 : x > y ? 1 : 0;
  return textValue(x).localeCompare(textValue(y), 'pt-BR', {numeric:key === 'ref', sensitivity:'base'});
}
function saveCsv(records, paired, name) {
  const url = URL.createObjectURL(new Blob([exportCsv(records, paired)], {type:'text/csv;charset=utf-8'}));
  const link = el('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

/** Mount a results view. Call the returned function to detach its listeners. */
export function mountResults(host, records, {filename = '', date = '', paired = false, onBack, onReset} = {}) {
  mounts.get(host)?.();
  const controller = new AbortController();
  const {signal} = controller;
  const heading = Array.from(host.children).find(node => /^H[1-6]$/.test(node.tagName));
  const root = el('div','rd-dashboard');
  host.replaceChildren(...(heading ? [heading] : []), root);
  const state = {status:'all', reason:'', query:'', sort:'', direction:1, page:0, size:25, expanded:new Set()};
  const pending = records.filter(r => r.issues.size);
  const clearCount = records.length - pending.length;
  const reasons = new Map();
  for (const record of pending) for (const reason of record.issues)
    reasons.set(reason, (reasons.get(reason) || 0) + 1);
  const reasonList = [...reasons].sort((a,b) => b[1]-a[1] || a[0].localeCompare(b[0],'pt-BR'));
  const searchable = records.map(r => normalize([r.sku,r.description,r.invoiceKey].join(' ')));
  const total = records.reduce((sum,r) => sum + (r.total ?? 0n), 0n);
  const missing = records.filter(r => r.total == null).length;

  const meta = el('div','rd-meta');
  if (filename) {
    const file = el('span','rd-filename',filename);
    meta.append(file);
  }
  if (date) meta.append(el('span','rd-date','Data indicada no inventário · ' + date + ' · a confirmar'));
  if (meta.childNodes.length) root.append(meta);

  const stats = el('div','rd-stats');
  stats.id = 'stats';
  const statData = [
    ['Registros', number.format(records.length), ''],
    ['Com pendências', number.format(pending.length), 'rd-stat-alert'],
    ['Sem pendências', number.format(clearCount), ''],
    ['Valor do estoque', displayMoney(total), 'rd-stat-money']
  ];
  for (const [caption,value,style] of statData) {
    const stat = el('div','rd-stat ' + style);
    stat.append(el('span','rd-stat-label',caption), el('strong','rd-stat-value',value));
    stats.append(stat);
  }
  root.append(stats);
  const overview = el('div','rd-overview');
  const note = el('p','rd-note');
  note.id = 'resultNote';
  note.textContent = (missing ? number.format(missing) + (missing === 1 ? ' registro sem valor ficou fora da soma. ' : ' registros sem valor ficaram fora da soma. ') : '') +
    (paired ? 'Conferência aritmética por sequência. A comparação com o total auxiliar depende da compatibilidade das unidades e do período. ' : 'Conferência de quantidade, custo unitário e total. ') +
    'Fórmulas usam os resultados salvos na planilha.';
  overview.append(note);

  const exportBar = el('div','rd-export');
  const exportAll = button('Exportar registros CSV','btn btn-primary','export-all');
  exportAll.id = 'exportAll';
  const exportIssues = button('Exportar pendências CSV','btn btn-secondary','export-issues');
  exportIssues.id = 'exportIssues';
  exportIssues.disabled = pending.length === 0;
  exportBar.append(exportAll, exportIssues);
  overview.append(exportBar);
  root.append(overview);

  const workspace = el('section','rd-workspace');
  const title = el('div','rd-section-title');
  title.append(el('h3','rd-heading','Explorar registros'));
  const resetFilters = button('Limpar filtros','btn btn-ghost rd-reset-filter','clear-filters');
  title.append(resetFilters);
  workspace.append(title);

  const toolbar = el('div','rd-toolbar');
  const segments = el('div','rd-segments');
  segments.setAttribute('role','group');
  segments.setAttribute('aria-label','Filtrar por situação');
  for (const [key,name,count] of [['all','Todos',records.length],['issues','Pendentes',pending.length],['clear','Sem alertas',clearCount]]) {
    const item = button('', 'rd-segment','status',key);
    item.append(el('span','',name),el('span','rd-count',number.format(count)));
    item.setAttribute('aria-pressed',String(key === 'all'));
    segments.append(item);
  }
  toolbar.append(segments);

  const search = el('input','rd-search');
  search.type = 'search';
  search.placeholder = 'Código, descrição ou chave da NF-e';
  search.autocomplete = 'off';
  search.setAttribute('aria-label','Buscar código, descrição ou chave da NF-e');
  const searchField = label('Buscar registros', search, 'rd-field rd-search-field');
  toolbar.append(searchField);
  workspace.append(toolbar);

  const reasonDetails = el('details','rd-reasons');
  const reasonSummary = el('summary','rd-reason-summary');
  reasonSummary.append(el('span','','Filtrar por motivo'),el('span','rd-count',number.format(reasonList.length)));
  reasonDetails.append(reasonSummary);
  const reasonButtons = el('div','rd-reason-list');
  reasonButtons.id = 'groups';
  if (!reasonList.length) reasonButtons.append(el('p','rd-muted','Nenhuma pendência identificada.'));
  reasonList.forEach(([reason,count],i) => {
    const item = button('', 'rd-reason','reason',i);
    item.append(el('span','',reason),el('span','rd-count',number.format(count)));
    item.setAttribute('aria-pressed','false');
    reasonButtons.append(item);
  });
  reasonDetails.append(reasonButtons);
  workspace.append(reasonDetails);

  const mobileSort = el('div','rd-mobile-sort');
  const sortSelect = el('select','rd-sort-select');
  const original = el('option','','Ordem original');
  original.value = '';
  sortSelect.append(original);
  for (const [key,name] of columns) {
    const opt = el('option','',name);
    opt.value = key;
    sortSelect.append(opt);
  }
  const sortDirection = button('Crescente','btn btn-secondary','direction');
  mobileSort.append(label('Ordenar por',sortSelect),sortDirection);
  workspace.append(mobileSort);
  sortSelect.addEventListener('change', () => {
    state.sort = sortSelect.value; state.direction = 1; state.page = 0; draw();
  }, {signal});

  const statusLine = el('p','rd-status-line');
  statusLine.setAttribute('role','status');
  statusLine.setAttribute('aria-live','polite');
  workspace.append(statusLine);
  const tableWrap = el('div','rd-table-wrap');
  tableWrap.tabIndex = 0;
  tableWrap.setAttribute('role','region');
  tableWrap.setAttribute('aria-label','Tabela de registros, com rolagem horizontal quando necessário');
  const table = el('table','rd-table');
  const head = el('thead');
  const headRow = el('tr');
  for (const [key,name] of columns) {
    const cell = el('th');
    cell.scope = 'col';
    cell.dataset.column = key;
    cell.setAttribute('aria-sort','none');
    const sort = button('', 'rd-sort','sort',key);
    sort.append(el('span','',name),el('span','rd-sort-mark','↕'));
    sort.lastChild.setAttribute('aria-hidden','true');
    cell.append(sort);
    headRow.append(cell);
  }
  const detailHead = el('th','rd-detail-head','Detalhes');
  detailHead.scope = 'col';
  headRow.append(detailHead);
  head.append(headRow);
  const body = el('tbody');
  body.id = 'resultRows';
  table.append(head,body);
  tableWrap.append(table);
  workspace.append(tableWrap);
  const empty = el('div','rd-empty');
  empty.append(el('strong','','Nenhum registro encontrado'),el('p','','Ajuste a busca ou limpe os filtros para consultar os registros disponíveis.'));
  empty.append(button('Limpar filtros','btn btn-secondary','clear-filters'));
  workspace.append(empty);

  const footer = el('div','rd-pagination');
  const size = el('select','rd-size');
  for (const amount of [25,50,100]) {
    const opt = el('option','',number.format(amount));
    opt.value = String(amount);
    size.append(opt);
  }
  footer.append(label('Por página',size,'rd-size-field'));
  const pager = el('div','rd-pager');
  const prev = button('Anterior','btn btn-secondary','prev');
  const pageInfo = el('span','rd-page-info');
  const next = button('Próxima','btn btn-secondary','next');
  pager.append(prev,pageInfo,next);
  footer.append(pager);
  workspace.append(footer);
  root.append(workspace);

  if (onBack || onReset) {
    const actions = el('div','rd-bottom-actions');
    if (onBack) actions.append(button('Revisar importação','btn btn-ghost','back'));
    if (onReset) actions.append(button('Nova importação','btn btn-secondary','reset'));
    root.append(actions);
  }

  function filtered() {
    const terms = normalize(state.query).split(' ').filter(Boolean);
    const list = [];
    records.forEach((r,i) => {
      if (state.status === 'issues' && !r.issues.size) return;
      if (state.status === 'clear' && r.issues.size) return;
      if (state.reason && !r.issues.has(state.reason)) return;
      if (terms.length && !terms.every(term => searchable[i].includes(term))) return;
      list.push({r,i});
    });
    if (state.sort) list.sort((a,b) => {
      const av = a.r[state.sort], bv = b.r[state.sort];
      if (state.sort !== 'status' && (av == null || bv == null)) return av == null && bv == null ? a.i-b.i : av == null ? 1 : -1;
      return compare(a.r,b.r,state.sort) * state.direction || a.i-b.i;
    });
    return list;
  }
  function detailRow(r,i) {
    const row = el('tr','rd-detail-row');
    row.id = 'rd-detail-' + i;
    const cell = el('td');
    cell.colSpan = columns.length + 1;
    const content = el('div','rd-detail-content');
    const values = el('dl','rd-detail-values');
    for (const [name,value] of [
      ['Custo unitário',displayNumber(r.unit)],
      ['Total na planilha',displayMoney(r.reportedTotal)],
      ['Total calculado',displayMoney(r.calculated)],
      ['Chave da NF-e',r.invoiceKey || 'Não informada']
    ]) {
      const pair = el('div','rd-detail-value');
      pair.append(el('dt','',name),el('dd','',value));
      values.append(pair);
    }
    content.append(values);
    if (r.issues.size) {
      const list = el('ul','rd-issue-list');
      for (const issue of r.issues) list.append(el('li','',issue));
      content.append(el('strong','rd-detail-label','Pendências do registro'),list);
    }
    cell.append(content);
    row.append(cell);
    return row;
  }
  function draw() {
    const list = filtered();
    const pages = Math.max(1,Math.ceil(list.length/state.size));
    state.page = Math.min(Math.max(0,state.page),pages-1);
    const first = state.page * state.size;
    const last = Math.min(first + state.size,list.length);
    statusLine.textContent = list.length ? number.format(first+1) + '–' + number.format(last) + ' de ' + number.format(list.length) + ' registros' : '0 registros encontrados';
    tableWrap.hidden = list.length === 0;
    empty.hidden = list.length !== 0;
    footer.hidden = list.length === 0;
    prev.disabled = state.page === 0;
    next.disabled = state.page >= pages-1;
    pageInfo.textContent = 'Página ' + number.format(state.page+1) + ' de ' + number.format(pages);
    for (const b of segments.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.dataset.value === state.status));
    for (const b of reasonButtons.querySelectorAll('button')) b.setAttribute('aria-pressed',String(reasonList[Number(b.dataset.value)]?.[0] === state.reason));
    sortSelect.value = state.sort;
    sortDirection.disabled = !state.sort;
    sortDirection.textContent = state.direction === 1 ? 'Crescente' : 'Decrescente';
    for (const th of headRow.querySelectorAll('[data-column]')) {
      const active = th.dataset.column === state.sort;
      th.setAttribute('aria-sort',active ? state.direction === 1 ? 'ascending' : 'descending' : 'none');
      th.querySelector('.rd-sort-mark').textContent = active ? state.direction === 1 ? '↑' : '↓' : '↕';
    }
    body.replaceChildren();
    for (const {r,i} of list.slice(first,last)) {
      const row = el('tr','rd-record-row');
      row.append(el('td','rd-ref',r.ref || '—'),el('td','rd-code',r.sku || '—'),el('td','rd-description',r.description || '—'),
        el('td','rd-numeric',displayNumber(r.quantity)),el('td','rd-numeric rd-money',displayMoney(r.total)));
      for (const [index,name] of ['Referência','Código','Descrição','Quantidade','Valor total'].entries())
        row.children[index].dataset.label = name;
      const status = el('td','rd-status-cell');
      status.dataset.label = 'Situação';
      status.append(el('span','rd-badge ' + (r.issues.size ? 'rd-badge-pending' : 'rd-badge-clear'),r.issues.size ? 'Pendente' : 'Sem pendências'));
      row.append(status);
      const detail = el('td','rd-toggle-cell');
      const toggle = button(state.expanded.has(i) ? 'Fechar' : 'Abrir','rd-detail-toggle','detail',i);
      toggle.setAttribute('aria-label',(state.expanded.has(i) ? 'Fechar' : 'Abrir') + ' detalhes do registro ' + (r.ref || i+1));
      toggle.setAttribute('aria-expanded',String(state.expanded.has(i)));
      toggle.setAttribute('aria-controls','rd-detail-' + i);
      detail.append(toggle);
      row.append(detail);
      body.append(row);
      if (state.expanded.has(i)) body.append(detailRow(r,i));
      else {
        const placeholder = el('tr');
        placeholder.id = 'rd-detail-' + i;
        placeholder.hidden = true;
        body.append(placeholder);
      }
    }
  }
  function clearFilters() {
    state.status = 'all'; state.reason = ''; state.query = ''; state.page = 0;
    search.value = '';
  }
  root.addEventListener('click', event => {
    const target = event.target.closest('button[data-action]');
    if (!target || !root.contains(target)) return;
    const action = target.dataset.action, value = target.dataset.value;
    if (action === 'export-all') return saveCsv(records,paired,'conferencia-estoque.csv');
    if (action === 'export-issues') return saveCsv(pending,paired,'pendencias-estoque.csv');
    if (action === 'back') return onBack?.();
    if (action === 'reset') return onReset?.();
    if (action === 'status') {
      state.status = value; state.reason = ''; state.page = 0;
    } else if (action === 'reason') {
      const reason = reasonList[Number(value)]?.[0] || '';
      state.reason = state.reason === reason ? '' : reason;
      state.status = state.reason ? 'issues' : 'all'; state.page = 0;
    } else if (action === 'direction') {
      state.direction *= -1; state.page = 0;
    } else if (action === 'clear-filters') clearFilters();
    else if (action === 'sort') {
      state.direction = state.sort === value ? -state.direction : 1;
      state.sort = value; state.page = 0;
    } else if (action === 'prev') state.page--;
    else if (action === 'next') state.page++;
    else if (action === 'detail') {
      const index = Number(value);
      if (state.expanded.has(index)) state.expanded.delete(index); else state.expanded.add(index);
      const wasOpen = target.getAttribute('aria-expanded') === 'true';
      const placeholder = body.querySelector('#rd-detail-' + index);
      const replacement = wasOpen ? el('tr') : detailRow(records[index],index);
      if (wasOpen) { replacement.id = 'rd-detail-' + index; replacement.hidden = true; }
      placeholder.replaceWith(replacement);
      target.textContent = wasOpen ? 'Abrir' : 'Fechar';
      target.setAttribute('aria-expanded',String(!wasOpen));
      target.setAttribute('aria-label',(wasOpen ? 'Abrir' : 'Fechar') + ' detalhes do registro ' + (records[index].ref || index+1));
      return;
    }
    draw();
  }, {signal});
  search.addEventListener('input', () => { state.query = search.value; state.page = 0; draw(); }, {signal});
  size.addEventListener('change', () => { state.size = Number(size.value); state.page = 0; draw(); }, {signal});
  const cleanup = () => {
    controller.abort();
    if (mounts.get(host) === cleanup) mounts.delete(host);
  };
  mounts.set(host,cleanup);
  draw();
  return cleanup;
}
