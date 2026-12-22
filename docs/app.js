import {openFile} from './import.js';
import {mountMapping} from './mapping.js';
import {mountResults} from './results.js';

const byId = id => document.getElementById(id);
const svgNS = 'http://www.w3.org/2000/svg';
const picker = byId('file');
const drop = byId('drop');
const mapping = byId('mappingPanel');
const results = byId('resultPanel');
const progress = byId('progress');
const tabOrder = ['file', 'columns', 'result'];
const steps = [byId('stepFile'), byId('stepColumns'), byId('stepResult')];
const titles = {columns: 'Conferir colunas', result: 'Resultado da conferência'};
let stage = 'file';
let current = null;
let cleanupResults;
let reading = false;
let dragDepth = 0;

function icon(name) {
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(svgNS, 'use');
  use.setAttribute('href', '#' + name);
  svg.append(use);
  return svg;
}

function showStage(next, moveFocus = true) {
  stage = next;
  document.body.dataset.stage = stage;
  const start = stage === 'file';
  byId('uploadPanel').hidden = !start;
  byId('workspace').hidden = start;
  mapping.hidden = stage !== 'columns';
  results.hidden = stage !== 'result';
  (start ? byId('initialProgress') : byId('progressHolder')).append(progress);
  const currentStep = tabOrder.indexOf(stage);
  steps.forEach((step, index) => {
    if (index === currentStep) step.setAttribute('aria-current', 'step');
    else step.removeAttribute('aria-current');
    const complete = index < currentStep;
    step.classList.toggle('complete', complete);
    const dot = step.querySelector('.step-dot');
    dot.setAttribute('aria-hidden','true');
    dot.replaceChildren(complete ? icon('check') : document.createTextNode(index + 1));
    step.disabled = reading || currentStep === index || (index === 1 && !current) || (index === 2 && !current?.result);
  });
  byId('resume').hidden = !start || !current;
  if (!start) byId('pageTitle').textContent = titles[stage];
  if (moveFocus) {
    byId(start ? 'welcome' : 'pageTitle').focus({preventScroll: true});
    window.scrollTo(0,0);
  }
}

function showStatus(message = '', error = false) {
  for (const id of ['notice','workspaceNotice']) {
    const item = byId(id);
    item.hidden = !message || (stage === 'file') !== (id === 'notice');
    item.textContent = item.hidden ? '' : message;
    item.classList.toggle('error', error);
  }
}

function showLoading(value) {
  reading = value;
  drop.setAttribute('aria-busy', String(value));
  byId('choose').disabled = value;
  byId('reset').disabled = value;
  byId('resume').disabled = value;
  byId('choose').lastElementChild.textContent = value ? 'Lendo planilha…' : 'Selecionar arquivo';
  showStage(stage, false);
}

function fileSize(size) {
  const n = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1});
  return size >= 1024 ** 2 ? n.format(size / 1024 ** 2) + ' MB' :
    size >= 1024 ? n.format(size / 1024) + ' KB' : n.format(size) + ' B';
}

function renderResult(session, result) {
  if (session !== current) return;
  cleanupResults?.();
  session.result = result;
  cleanupResults = mountResults(results, result.records, {
    date: result.date,
    paired: result.paired,
    onBack: () => showStage('columns')
  });
  showStage('result');
}

async function loadFile(file) {
  if (!file || reading) return;
  showStatus();
  showLoading(true);
  try {
    const book = await openFile(file);
    const session = {filename: file.name, result: null};
    const nextMapping = document.createElement('div');
    await mountMapping(nextMapping, book, {
      filename: file.name,
      onRun: result => renderResult(session, result),
      onBack: () => showStage('file')
    });
    nextMapping.addEventListener('mappingchange', () => {
      if (current !== session || !session.result) return;
      session.result = null;
      cleanupResults?.();
      cleanupResults = undefined;
      results.replaceChildren();
      showStage(stage, false);
    });
    cleanupResults?.();
    cleanupResults = undefined;
    results.replaceChildren();
    current = session;
    mapping.replaceChildren(nextMapping);
    byId('fileName').textContent = file.name;
    byId('fileName').title = file.name;
    byId('fileSize').textContent = fileSize(file.size);
    showStage('columns');
  } catch (error) {
    showStatus(error.message || 'Não foi possível ler a planilha. Verifique o arquivo e tente novamente.', true);
  } finally {
    picker.value = '';
    showLoading(false);
  }
}

function openPicker() {
  if (!reading) picker.click();
}

function openGuide(section) {
  const guide = byId('guideDialog');
  if (section) {
    const detail = byId(section);
    detail.open = true;
    guide.showModal();
    detail.querySelector('summary').focus();
    detail.scrollIntoView({block: 'nearest'});
  } else {
    guide.showModal();
  }
}

function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  const button = byId('themeToggle');
  const label = dark ? 'Ativar tema claro' : 'Ativar tema escuro';
  button.setAttribute('aria-label', label);
  button.title = label;
  button.replaceChildren(icon(dark ? 'sun' : 'moon'));
  document.querySelector('meta[name="theme-color"]').content = dark ? '#101712' : '#f3f5ef';
}

function drawEngraving() {
  const svg = byId('engraving');
  const fragment = document.createDocumentFragment();
  for (let i = 0; i < 115; i++) {
    const base = 137 + i * 2.73;
    const d = [];
    for (let x = -15; x <= 505; x += 5) {
      const y = base - 45 * Math.cos((x - 70) * .0107 + i * .019)
        + (i / 7) * Math.sin(x * .017 + i * .012) - x * .125;
      d.push((x === -15 ? 'M' : 'L') + x + ' ' + y.toFixed(1));
    }
    const line = document.createElementNS(svgNS, 'path');
    line.setAttribute('d', d.join(' '));
    line.setAttribute('fill', 'none');
    line.setAttribute('stroke', i < 39 ? '#dfe3d3' : '#a6b79c');
    line.setAttribute('stroke-width', i % 4 === 0 ? '1.12' : '.8');
    line.setAttribute('opacity', Math.min(.69,.16 + .0062 * i).toFixed(2));
    fragment.append(line);
  }
  svg.append(fragment);
}

picker.addEventListener('change', () => loadFile(picker.files[0]));
byId('choose').addEventListener('click', openPicker);
byId('reset').addEventListener('click', openPicker);
byId('resume').addEventListener('click', () => showStage(current?.result ? 'result' : 'columns'));
drop.addEventListener('click', event => {
  if (!event.target.closest('button,input')) openPicker();
});
drop.addEventListener('dragenter', event => {
  event.preventDefault();
  if (!event.dataTransfer.types.includes('Files')) return;
  dragDepth++;
  if (!reading) drop.classList.add('drag');
});
drop.addEventListener('dragover', event => {
  event.preventDefault();
  event.dataTransfer.dropEffect = reading ? 'none' : 'copy';
});
drop.addEventListener('dragleave', () => {
  dragDepth = Math.max(0,dragDepth - 1);
  if (dragDepth === 0) drop.classList.remove('drag');
});
drop.addEventListener('drop', event => {
  event.preventDefault();
  dragDepth = 0;
  drop.classList.remove('drag');
  if (reading) return;
  if (event.dataTransfer.files.length !== 1) {
    showStatus('Solte uma planilha por vez.', true);
    return;
  }
  loadFile(event.dataTransfer.files[0]);
});
steps.forEach((button,index) => button.addEventListener('click', () => {
  showStatus();
  showStage(tabOrder[index]);
}));
byId('openGuide').addEventListener('click', () => openGuide());
byId('openFormat').addEventListener('click', () => openGuide('guideFile'));
byId('openPrivacy').addEventListener('click', () => openGuide('guidePrivacy'));
byId('guideDialog').querySelectorAll('[data-close]').forEach(button => {
  button.addEventListener('click', () => button.closest('dialog').close());
});
byId('themeToggle').addEventListener('click', () => {
  const dark = document.documentElement.dataset.theme !== 'dark';
  setTheme(dark);
  try { localStorage.setItem('concilia-theme', dark ? 'dark' : 'light'); }
  catch { /* O tema continua disponível nesta aba. */ }
});
setTheme(document.documentElement.dataset.theme === 'dark');
drawEngraving();
showStage('file', false);
