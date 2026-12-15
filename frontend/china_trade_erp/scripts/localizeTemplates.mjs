// One-time source migration: render known UI translations through Vue rather than patching painted text.
import fs from 'node:fs';
import path from 'node:path';
import { parse as parseSfc } from '@vue/compiler-sfc';
import { parse as parseTemplate } from '@vue/compiler-dom';
import { parse, parseExpression } from '@babel/parser';

const root = path.resolve('src');
const module = parse(fs.readFileSync(path.join(root, 'i18n.js'), 'utf8'), {sourceType:'module'});
const declaration = module.program.body.find(node => node.type === 'VariableDeclaration' && node.declarations[0].id.name === 'ru');
const translations = new Map(declaration.declarations[0].init.properties.filter(p => p.type === 'ObjectProperty' && p.value.type === 'StringLiteral').map(p => [p.key.value, p.value.value]));
const reverse = new Map([...translations].map(([key,value]) => [value,key]));
const chatModule = parse(fs.readFileSync(path.join(root, 'utils/chatTranslations.js'), 'utf8'), {sourceType:'module'});
const chatObject = chatModule.program.body.find(n=>n.type==='VariableDeclaration' && n.declarations[0].id.name==='en').declarations[0].init;
const chatTranslations = new Map(chatObject.properties.filter(p=>p.type==='ObjectProperty' && p.value.type==='StringLiteral').map(p=>[p.key.value,p.value.value]));
const chatReverse = new Map([...chatTranslations].map(([key,value])=>[value,key]));
const keyFor = text => translations.has(text) ? text : reverse.get(text);
const call = key => `$t('${key.replaceAll('\\', '\\\\').replaceAll("'", "\\'").replaceAll('\n', '\\n')}')`;
const files = fs.readdirSync(root, {recursive:true}).filter(file => file.endsWith('.vue'));
let total = 0;
for (const file of files) {
  const filename = path.join(root,file), source = fs.readFileSync(filename,'utf8');
  const {descriptor} = parseSfc(source), template = descriptor.template;
  if (!template) continue;
  const ast = parseTemplate(template.content), edits = [];
  const add = (start,end,text) => edits.push({start,end,text});
  const all = [];
  function collect(node,parent=null) { if (node.type===1) all.push({node,parent}); for (const child of node.children || []) collect(child,node); }
  collect(ast);
  function expr(expression, chat=false) {
    if (!expression || /\$(?:chatT|t)\(/.test(expression.content)) return;
    let tree;
    try { tree = parseExpression(expression.content); } catch { return; }
    function visit(node,parent=null,key='') {
      if (!node || typeof node !== 'object') return;
      if (node.type==='StringLiteral' && (!parent || (parent.type==='ConditionalExpression' && ['consequent','alternate'].includes(key)))) {
        const name = chat ? (chatTranslations.has(node.value) ? node.value : chatReverse.get(node.value)) : keyFor(node.value);
        if (name) add(expression.loc.start.offset+node.start, expression.loc.start.offset+node.end, chat ? call(name).replace('$t(', '$chatT(') : call(name));
      }
      for (const [childKey,child] of Object.entries(node)) {
        if (['loc','extra','comments'].includes(childKey)) continue;
        if (Array.isArray(child)) child.forEach(value => visit(value,node,childKey));
        else if (child && typeof child==='object') visit(child,node,childKey);
      }
    }
    visit(tree);
  }
  function walk(node,skip=false,chat=/Chat/.test(file)) {
    if (node.type===1) {
      chat ||= node.props.some(p=>p.name==='data-chat-ui');
      skip ||= node.props.some(p => p.name==='data-i18n-skip') || ['script','style'].includes(node.tag);
    }
    if (skip) return;
    if (node.type===2) {
      const trimmed=node.content.trim(), key=chat ? (chatTranslations.has(trimmed) ? trimmed : chatReverse.get(trimmed)) : keyFor(trimmed);
      if (key) add(node.loc.start.offset,node.loc.end.offset,node.content.replace(trimmed,`{{ ${chat ? call(key).replace('$t(', '$chatT(') : call(key)} }}`));
    }
    if (node.type===5) expr(node.content,chat);
    if (node.type===1) for (const p of node.props) {
      if (p.type===6 && ['placeholder','title','aria-label'].includes(p.name) && p.value) {
        const key=chat ? (chatTranslations.has(p.value.content) ? p.value.content : chatReverse.get(p.value.content)) : keyFor(p.value.content);
        if (key) add(p.loc.start.offset,p.loc.end.offset,`:${p.name}="${(chat ? call(key).replace('$t(', '$chatT(') : call(key)).replaceAll('"','&quot;')}"`);
      }
      if (p.type===7 && p.name==='bind' && ['placeholder','title','aria-label'].includes(p.arg?.content)) expr(p.exp,chat);
    }
    for (const child of node.children || []) walk(child,skip,chat);
  }
  walk(ast);
  const controls = all.filter(({node}) => ['input','select','textarea'].includes(node.tag) && node.props.some(p => p.name==='required')).map(({node})=>node);
  for (const {node:label,parent} of all.filter(({node})=>node.tag==='label')) {
    if (label.loc.source.includes('required-marker')) continue;
    const forId=label.props.find(p=>p.name==='for')?.value?.content;
    const matches=controls.filter(control => forId ? control.props.some(p=>p.name==='id' && p.value?.content===forId) :
      (control.loc.start.offset>label.loc.start.offset && control.loc.end.offset<label.loc.end.offset) ||
      (parent?.tag==='div' && control.loc.start.offset>parent.loc.start.offset && control.loc.end.offset<parent.loc.end.offset && parent.children.filter(n=>n.tag==='label').length===1));
    if (!matches.length) continue;
    const childControl=label.children?.find(n=>n.type===1 && ['input','select','textarea'].includes(n.tag));
    const pos=childControl?.loc.start.offset ?? label.loc.start.offset+label.loc.source.lastIndexOf('</label');
    add(pos,pos,'<span class="required-marker" aria-hidden="true">*</span>');
  }
  if (!edits.length) continue;
  let content=template.content;
  for (const edit of edits.sort((a,b)=>b.start-a.start || b.end-a.end)) content=content.slice(0,edit.start)+edit.text+content.slice(edit.end);
  fs.writeFileSync(filename,source.slice(0,template.loc.start.offset)+content+source.slice(template.loc.end.offset));
  total += edits.length;
  console.log(`${file}: ${edits.length}`);
}
console.log(`Total: ${total} localized labels/required markers`);
