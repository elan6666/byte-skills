import { mountDesk } from './desk.js';
import { catalog } from './actions.mjs';
const $ = (s, root = document) => root.querySelector(s);
const native = (action) => window.webkit.messageHandlers.byte.postMessage(action);
const node = (tag, text, cls) => {
  const n = document.createElement(tag);
  if (text) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
function button(text, action, cls = '') {
  const b = node('button', text, cls);
  b.type = 'button';
  b.onclick = action;
  return b;
}
const demo = new URL(location.href).searchParams.get('project') === 'demo-office';
const rooms =
  !demo &&
  (/^#rooms=[a-f0-9]{64}$/.test(location.hash) ||
    !!sessionStorage.getItem('byte.rooms.' + new URL(location.href).searchParams.get('project')));
const library = node('dialog', '', 'b-library');
library.setAttribute('aria-label', 'Byte 工作流');
document.body.append(library);
const openLib = button(
  '工作流',
  () => {
    library.showModal();
    search.focus();
  },
  'b-strong',
);
openLib.id = 'byte-library';
mountDesk({ native, demo, rooms, openLib, node, button, $ });
const head = node('header');
const name = node('div');
name.append(node('h2', 'Byte 工作流'), node('p', '选择操作，生成交给原会话的指令。复制后由你决定何时发送。'));
head.append(
  name,
  button('关闭', () => library.close()),
);
const body = node('div', '', 'b-body'),
  list = node('div', '', 'b-list'),
  pane = node('div', '', 'b-pane');
const search = node('input');
search.type = 'search';
search.placeholder = '搜索名称或技能';
search.setAttribute('aria-label', '搜索工作流');
const entries = node('div');
list.append(search, entries);
body.append(list, pane);
library.append(head, body);
const drafts = new Map();
let current = catalog[0];
function show(item) {
  current = item;
  const [key, title, group, desc] = item,
    cmd = '$byte-' + key;
  const label = node('label', '本次目标和约束');
  label.htmlFor = 'byte-goal';
  const goal = node('textarea');
  goal.id = label.htmlFor;
  goal.placeholder = '说明问题、期望产物或验收条件…';
  goal.value = drafts.get(key) || '';
  const preview = node('pre');
  function update() {
    drafts.set(key, goal.value);
    preview.textContent = cmd + ' ' + desc + (goal.value.trim() ? '\n' + goal.value.trim() : '');
  }
  goal.oninput = update;
  update();
  const copy = button(
    '复制给原会话',
    async () => {
      try {
        await navigator.clipboard.writeText(preview.textContent);
        copy.textContent = '已复制';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(preview);
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = '已选中，按 ⌘C';
      }
      setTimeout(() => (copy.textContent = '复制给原会话'), 2000);
    },
    'b-copy',
  );
  const footer = node('footer');
  footer.append(node('small', '需要原会话已安装对应 Byte 技能'), copy);
  pane.replaceChildren(
    node('code', group + '   /   ' + cmd),
    node('h2', title),
    node('p', desc),
    label,
    goal,
    node('label', '指令预览'),
    preview,
    footer,
  );
  for (const b of entries.querySelectorAll('button'))
    b.setAttribute('aria-pressed', String(b.dataset.key === key));
}
function render() {
  const q = search.value.trim().toLowerCase();
  entries.replaceChildren();
  for (const item of catalog.filter(([key, title, g]) => (title + g + '$byte-' + key).includes(q))) {
    const b = button(item[1], () => show(item));
    b.dataset.key = item[0];
    b.append(node('small', item[2]));
    entries.append(b);
  }
  if (!entries.childElementCount) {
    entries.append(node('p', '没有匹配项'));
    pane.replaceChildren(node('p', '换一个名称试试。'));
    return;
  }
  const selected = [...entries.children].find((b) => b.dataset.key === current[0]) || entries.firstChild;
  selected.click();
}
search.oninput = render;
render();
