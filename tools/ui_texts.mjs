// Finds texts for people that are written straight into the interface code, and moves them into the language files.
//   node tools/ui_texts.mjs                     number of fixed texts per file (read by tests/test_i18n.py)
//   node tools/ui_texts.mjs list <file>         the texts of one file, numbered
//   node tools/ui_texts.mjs apply <file> <spec> replaces them, see docs/uebersetzen.md
// A line ending in "// i18n-ok" is left out (identifiers, storage formats, brand names).
import { readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseAst } from '../frontend/node_modules/rolldown/dist/parse-ast-index.mjs';

const SRC = join(dirname(dirname(fileURLToPath(import.meta.url))), 'frontend', 'src');
const TEXT_ATTRS = /^(title|placeholder|alt|label|sub|hint|text|desc|note|aria-label|unit|suffix)$/;
const SKIP_ATTRS = /^(className|class|style|d|id|key|type|name|role|href|src|viewBox|fill|stroke|transform|points|data-.*|cls|tone|points|gradientUnits|autoComplete|inputMode|strokeDasharray)$/;
const CLASS_WORD = /^(flex|grid|block|hidden|inline|relative|absolute|fixed|sticky|truncate|uppercase|italic|underline|group|border|rounded|transition|card|btn|tabular|isolate|contents|visible|invisible|container|animate|pressable|chip|none|auto|solid|round|butt|middle|start|end|smooth|center|both|ease|linear|infinite|normal|bold)$/;
const QUIET_CALLS = /^(console\.\w+|t|msg|term|fetch|localStorage\.\w+|sessionStorage\.\w+|.*\.(includes|startsWith|endsWith|indexOf|split|replace|replaceAll|querySelector|querySelectorAll|closest|addEventListener|removeEventListener|getItem|setItem|append|test|match|localeCompare|getAttribute|setAttribute|hasAttribute|createElement|getContext|dispatchEvent|toLocaleDateString|toLocaleTimeString|toLocaleString)|new (Set|RegExp|Event|CustomEvent|URL|Intl\..*)|load|peek|put|prefetch|useData|useMany|getSetting|setSetting|kvGet|kvSet|kvDel|kvUpdate|on|import)$/;

// names, addresses and commands: the same in every language
const NEUTRAL = /^(DepotLive|ntfy|Claude Code|Claude Desktop|Codex|ChatGPT|TradingView|CSV|Global|🇩🇪 DAX|EUR \(€\)|musterbroker|Beispielbank|Yahoo|Tradegate|Token|http:\/\/\S*|\.\/\S+( check)?|\.localhost|localhost\S*|\/etc\/hosts|127\.0\.0\.1 name|python backend\/.*|claude mcp add [^]*|\[mcp_servers[^]*|(Read|Edit)\([^]*|WebFetch\([^]*|URL: \{url\}[^]*|[{}\d\s\p{P}\p{S}]*(\{\w+\}[\s\p{P}\p{S}\d]*)+)$/u;

const letters = (s) => /\p{L}{2,}/u.test(s) && !/^[a-z]+(-[a-z0-9]+)+$/.test(s);

/** Is this string literal something a person reads? Errs on the side of yes for German, no for code. */
function readable(s) {
  if (!letters(s)) return false;
  if (/[äöüßÄÖÜ„“…]/.test(s)) return true;
  if (/^(https?:|\/|\.\/|#|[MmLlCcZz]\s?-?[\d{])/.test(s)) return false;
  const words = s.trim().split(/\s+/);
  if (words.some((w) => /[a-z]-[a-z0-9[]|:[a-z[-]|\[.*\]|^\w+=/.test(w) || CLASS_WORD.test(w)) && !/\p{Lu}\p{Ll}+/u.test(s)) return false;
  if (words.length === 1) return /^\(?\p{Lu}[\p{L}-]*\p{Ll}[.:!?)]*$/u.test(words[0]);
  return words.filter((w) => /^[„(]?\p{L}{2,}[.,:;!?)“]*$/u.test(w)).length >= 2 || /\p{Lu}\p{Ll}{2,}/u.test(s);
}

/** The fixed parts of a template: next to a value a single word is enough ("noch ${n}"). */
const readableAround = (quasis) => readable(quasis.join(' ')) || (quasis.some((q) => /\s/.test(q))
  && !quasis.some((q) => /[a-z]-[a-z0-9[]|[{}<>=;/]/.test(q))
  && quasis.join(' ').split(/\s+/).some((w) => /^\(?\p{L}{3,}[.,:)]*$/u.test(w) && !CLASS_WORD.test(w)));

/** JSX puts text on several lines together like this. */
function jsxText(raw) {
  const lines = raw.split(/\r\n|\n|\r/);
  return lines.map((line, i) => {
    let l = line.replace(/\t/g, ' ');
    if (i > 0) l = l.trimStart();
    if (i < lines.length - 1) l = l.trimEnd();
    return l;
  }).filter((l) => l).join(' ');
}
const entity = (s) => s.replace(/&nbsp;/g, '\u00a0').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"');

function nameOf(expr) {
  if (expr.type === 'Identifier') return expr.name;
  if (expr.type === 'MemberExpression' && !expr.computed) return expr.property.name;
  if (expr.type === 'CallExpression') return expr.arguments.length ? nameOf(expr.arguments[0]) : nameOf(expr.callee);
  if (expr.type === 'ChainExpression') return nameOf(expr.expression);
  return 'x';
}
function names(exprs) {
  const used = {};
  return exprs.map((e) => { const n = nameOf(e); used[n] = (used[n] || 0) + 1; return used[n] > 1 ? `${n}${used[n]}` : n; });
}

export function texts(code, file = 'x.jsx') {
  const ast = parseAst(code, { lang: 'jsx' });
  const lines = code.split('\n');
  const ok = new Set();
  lines.forEach((l, i) => /i18n-ok/.test(l) && ok.add(i + 1));
  const starts = [0];
  for (let i = 0; i < code.length; i++) if (code[i] === '\n') starts.push(i + 1);
  const lineOf = (pos) => { let a = 0, b = starts.length - 1; while (a < b) { const m = (a + b + 1) >> 1; if (starts[m] <= pos) a = m; else b = m - 1; } return a + 1; };
  const found = [];
  const add = (f, ctx) => { const line = lineOf(f.start); f.shadow = ctx.shadow; if (!ok.has(line)) found.push({ ...f, line, neutral: NEUTRAL.test(f.text) }); };

  function visit(node, parent, key, ctx) {
    if (!node || typeof node.type !== 'string') return;
    const inFn = ctx.inFn || /Function/.test(node.type);
    // a value that is shown as it is stays one through "a ? x : y" and "a && x", but not inside a call or an element
    if (bindsT(node)) ctx = { ...ctx, shadow: true };
    let next = { ...ctx, inFn, child: ctx.child && /^(ConditionalExpression|LogicalExpression|JSXExpressionContainer|TemplateLiteral|ParenthesizedExpression)$/.test(node.type) };
    switch (node.type) {
      case 'ImportDeclaration': case 'ExportAllDeclaration': return;
      case 'JSXAttribute': {
        const name = node.name.type === 'JSXNamespacedName' ? `${node.name.namespace.name}:${node.name.name.name}` : node.name.name;
        if (SKIP_ATTRS.test(name)) { if (node.value?.type === 'JSXExpressionContainer' && !/^(className|style|d)$/.test(name)) next = { ...next, quiet: true }; else return; }
        if (node.value?.type === 'Literal') {
          const v = entity(node.value.value);
          if (TEXT_ATTRS.test(name) ? letters(v) : readable(v)) add({ kind: 'attr', text: v, vars: [], start: node.value.start, end: node.value.end }, next);
          return;
        }
        next = { ...next, attr: TEXT_ATTRS.test(name) };
        break;
      }
      case 'JSXElement': case 'JSXFragment': {
        next = { ...next, attr: false, quiet: false };
        if (node.type === 'JSXElement') visit(node.openingElement, node, 'openingElement', next);
        const kids = node.children;
        // texts and plain values that stand next to each other are one sentence
        for (let i = 0; i < kids.length;) {
          const run = [];
          while (i < kids.length && (kids[i].type === 'JSXText' || (kids[i].type === 'JSXExpressionContainer' && !/^JSX/.test(kids[i].expression.type)
            && !holdsJsx(kids[i].expression)))) run.push(kids[i++]);
          const parts = run.map((k) => (k.type === 'JSXText' ? entity(jsxText(k.value)) : k.expression.type === 'Literal' && typeof k.expression.value === 'string' ? k.expression.value : k.expression));
          if (parts.some((p) => typeof p === 'string' && letters(p))) {
            while (parts.length && typeof parts[0] === 'string' && !parts[0].trim()) { parts.shift(); run.shift(); }
            while (parts.length && typeof parts.at(-1) === 'string' && !parts.at(-1).trim()) { parts.pop(); run.pop(); }
            const vars = parts.filter((p) => typeof p !== 'string');
            const n = names(vars);
            let v = 0;
            const full = parts.map((p) => (typeof p === 'string' ? p : `{${n[v++]}}`)).join('');
            const lead = /^\s/.test(full) ? "{' '}" : '';
            const tail = /\s$/.test(full) ? "{' '}" : '';
            add({ kind: 'jsx', text: full.trim(), lead, tail, vars: vars.map((e, j) => [n[j], e]), start: run[0].start, end: run.at(-1).end, ws: code.slice(run[0].start, run.at(-1).end) }, next);
          }
          for (const k of run) if (k.type === 'JSXExpressionContainer') visit(k.expression, k, 'expression', { ...next, child: true });
          if (i < kids.length) { visit(kids[i], node, 'children', { ...next, child: true }); i++; }
        }
        return;
      }
      case 'BinaryExpression':
        if (/^(===|!==|==|!=|in)$/.test(node.operator)) next = { ...next, quiet: true };
        break;
      case 'SwitchCase':
        node.consequent.forEach((c) => visit(c, node, 'consequent', next));
        return;
      case 'CallExpression': case 'NewExpression': {
        const callee = `${node.type === 'NewExpression' ? 'new ' : ''}${code.slice(node.callee.start, node.callee.end).replace(/\?\./g, '.').replace(/\s+/g, ' ')}`;
        visit(node.callee, node, 'callee', next);
        const quiet = QUIET_CALLS.test(callee);
        node.arguments.forEach((a) => visit(a, node, 'arguments', quiet ? { ...next, quiet: true } : next));
        return;
      }
      case 'Property': {
        if (node.computed) visit(node.key, node, 'key', next);
        const k = node.key.name || node.key.value;
        visit(node.value, node, 'value', { ...next, quiet: /^(className|cls|tone|color|type|id|key|icon|method|headers|symbol)$/.test(k) || next.quiet, prop: k, attr: TEXT_ATTRS.test(k) });
        return;
      }
      case 'MemberExpression':
        visit(node.object, node, 'object', next);
        if (node.computed) visit(node.property, node, 'property', { ...next, quiet: true });
        return;
      case 'Literal':
        if (typeof node.value === 'string' && !ctx.quiet && ((ctx.attr || ctx.child) && !parent?.type.startsWith('Binary') ? letters(node.value) : readable(node.value))) {
          add({ kind: 'str', text: node.value, vars: [], start: node.start, end: node.end, module: !ctx.inFn, prop: parent?.type === 'Property' ? parent : null }, next);
        }
        return;
      case 'TemplateLiteral': {
        const n = names(node.expressions);
        const full = node.quasis.map((q, i) => q.value.cooked + (i < n.length ? `{${n[i]}}` : '')).join('');
                if (!ctx.quiet && parent?.type !== 'TaggedTemplateExpression' && (ctx.child || readableAround(node.quasis.map((q) => q.value.cooked)))) {
          add({ kind: 'tpl', text: full, vars: node.expressions.map((e, i) => [n[i], e]), start: node.start, end: node.end, module: !ctx.inFn, prop: parent?.type === 'Property' ? parent : null }, next);
        }
        node.expressions.forEach((e) => visit(e, node, 'expressions', { ...next, child: false }));
        return;
      }
      case 'FunctionDeclaration': case 'FunctionExpression': case 'ArrowFunctionExpression':
        next = { ...next, quiet: false, attr: false };
        break;
      default:
    }
    for (const k of Object.keys(node)) {
      const v = node[k];
      if (node.type === 'ConditionalExpression' && k === 'test') { visit(v, node, k, { ...next, child: false, attr: false }); continue; }
      if (Array.isArray(v)) v.forEach((c) => c && typeof c === 'object' && visit(c, node, k, next));
      else if (v && typeof v === 'object' && typeof v.type === 'string') visit(v, node, k, next);
    }
  }
  visit(ast, null, null, { inFn: false, quiet: false });
  return found.sort((a, b) => a.start - b.start || b.end - a.end).map((f, i) => ({ ...f, n: i + 1, file }));
}

/** Does this function have a variable called t of its own? Then t('…') inside would call that one. */
function bindsT(node) {
  if (/Function/.test(node.type) && node.params.some((p) => hasT(p))) return true;
  const body = node.type === 'BlockStatement' ? node.body : /^For/.test(node.type) ? [node.left ?? node.init] : [];
  return body.some((s) => s?.type === 'VariableDeclaration' && s.declarations.some((d) => hasT(d.id)));
}
function hasT(p) {
  if (!p) return false;
  if (p.type === 'Identifier') return p.name === 't';
  if (p.type === 'ObjectPattern') return p.properties.some((x) => hasT(x.value || x.argument));
  if (p.type === 'ArrayPattern') return p.elements.some(hasT);
  return hasT(p.left || p.argument);
}

function holdsJsx(node) {
  if (!node || typeof node !== 'object') return false;
  if (typeof node.type === 'string' && /^JSX/.test(node.type)) return true;
  return Object.values(node).some((v) => (Array.isArray(v) ? v.some(holdsJsx) : v && typeof v === 'object' && holdsJsx(v)));
}

export function sources(dir = SRC) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? sources(join(dir, f.name))
    : /\.jsx?$/.test(f.name) ? [join(dir, f.name)] : []));
}

/* spec, one line per text:   <number> <key> = <English>      the German comes from the code, {names} as listed
                              <number> -                       leave as it is
                              <number> ! <code>                put this code there instead (plurals, bold parts)
                              <number> <key> =                 key exists already
                              + <key> = <German> | <English>   more keys for "!" lines; a plural is one / other: "ein Tag // {n} Tage" */
function apply(file, specFile) {
  const code = readFileSync(file, 'utf8');
  const all = texts(code);
  const locale = (l) => join(SRC, 'locales', `${l}.json`);
  const dict = Object.fromEntries(['de', 'en'].map((l) => [l, JSON.parse(readFileSync(locale(l), 'utf8'))]));
  const set = (lang, key, value) => {
    const parts = value.split(' // ');
    const v = parts.length === 2 ? { one: parts[0], other: parts[1] } : value;
    if (key in dict[lang] && JSON.stringify(dict[lang][key]) !== JSON.stringify(v)) throw new Error(`${key}: already "${JSON.stringify(dict[lang][key])}", not "${value}"`);
    dict[lang][key] = v;
  };
  const edits = new Map();
  for (const raw of readFileSync(specFile, 'utf8').split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    let m;
    if ((m = /^\+ (\S+) = (.*) \| (.*)$/.exec(line))) { set('de', m[1], m[2]); set('en', m[1], m[3]); continue; }
    m = /^(\d+)\s+(?:(-)|!\s*(.*)|(\S+) =\s*(.*))$/.exec(line);
    if (!m) throw new Error(`not understood: ${line}`);
    const f = all[+m[1] - 1];
    if (!f) throw new Error(`no text number ${m[1]}`);
    if (m[2]) { edits.set(f, null); continue; }
    if (m[3] !== undefined) { edits.set(f, { code: m[3] }); continue; }
    if (m[5]) { set('de', m[4], f.text); set('en', m[4], m[5]); } else if (!(m[4] in dict.de)) throw new Error(`${m[4]}: unknown key`);
    edits.set(f, { key: m[4] });
  }
  const missing = all.filter((f) => !f.neutral && !edits.has(f));
  if (missing.length) throw new Error(`without a line: ${missing.map((f) => f.n).join(', ')}`);
  const list = [...edits].filter(([, e]) => e);
  const render = (from, to, self) => {
    let out = '', pos = from;
    for (const [f, e] of list) {
      if (f === self || f.start < pos || f.end > to || (self && !(f.start >= from))) continue;
      out += code.slice(pos, f.start) + piece(f, e);
      pos = f.end;
    }
    return out + code.slice(pos, to);
  };
  const piece = (f, e) => {
    if (f.shadow) throw new Error(`${f.n} (line ${f.line}): a variable here is called t, rename it first`);
    const vars = f.vars.map(([n, x]) => { const c = render(x.start, x.end, f); return c === n ? n : `${n}: ${c}`; });
    const call = e.code ?? `t('${e.key}'${vars.length ? `, { ${vars.join(', ')} }` : ''})`;
    if (f.kind === 'attr') return `{${call}}`;
    if (f.kind === 'jsx') {
      if (e.code) return e.code;
      const [, a, z] = [null, /^\s*/.exec(f.ws)[0], /\s*$/.exec(f.ws)[0]];
      return `${/\n/.test(a) ? a : ''}${f.lead}{${call}}${f.tail}${/\n/.test(z) ? z : ''}`;
    }
    return call;
  };
  // a fixed text in a constant outside every function would keep the language of the first moment: make it a getter
  for (const [f, e] of list) {
    if (!f.module || e.code) continue;
    if (!f.prop) throw new Error(`${f.n} (line ${f.line}) stands outside a function: move it by hand first or give code`);
    const k = f.prop.key;
    const call = piece(f, e);
    e.code = null; f.start = f.prop.start; f.end = f.prop.end; f.vars = [];
    e.code = `get ${code.slice(k.start, k.end)}() { return ${call}; }`;
  }
  list.sort(([a], [b]) => a.start - b.start || b.end - a.end);
  writeFileSync(file, withImport(render(0, code.length), file));
  for (const l of ['de', 'en']) writeFileSync(locale(l), dump(dict[l]));
  console.log(`${relative(SRC, file)}: ${list.length} of ${all.length}`);
}

function withImport(code, file) {
  const from = relative(SRC, file).includes('/') ? '../i18n' : './i18n';
  const own = new RegExp(`import \\{([^}]*)\\} from '${from.replace('.', '\\.')}';`).exec(code);
  if (own) return /(^|,)\s*t\s*(,|$)/.test(own[1]) ? code : code.replace(own[0], `import { t,${own[1]}} from '${from}';`);
  if (!/\bt\('/.test(code)) return code;
  const last = [...code.matchAll(/^(import|\} from) .*;$/gm)].filter((m) => !/^import \{$/.test(m[0])).at(-1);
  const at = last ? last.index + last[0].length + 1 : 0;
  return `${code.slice(0, at)}import { t } from '${from}';\n${code.slice(at)}`;
}

/** One line per text; keys stay together by their first part, in the order they came in. */
function dump(d) {
  const groups = new Map();
  for (const [k, v] of Object.entries(d)) { const g = k.split('.')[0]; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(`  ${JSON.stringify(k)}: ${JSON.stringify(v)}`); }
  return `{\n${[...groups.values()].map((g) => g.join(',\n')).join(',\n\n')}\n}\n`;
}

const [cmd, file, spec] = process.argv.slice(2);
if (resolve(process.argv[1] || '') === fileURLToPath(import.meta.url)) {
  if (cmd === 'list') for (const f of texts(readFileSync(file, 'utf8'))) console.log(`${f.n}${f.neutral ? ' =' : ''} [${f.line}${f.module ? ' M' : ''}] ${f.text}`);
  else if (cmd === 'apply') apply(resolve(file), spec);
  else if (cmd === 'format') for (const l of readdirSync(join(SRC, 'locales')).filter((f) => f.endsWith('.json'))) { const p = join(SRC, 'locales', l); writeFileSync(p, dump(JSON.parse(readFileSync(p, 'utf8')))); }
  else console.log(JSON.stringify(Object.fromEntries(sources().map((f) => [relative(SRC, f), texts(readFileSync(f, 'utf8')).filter((x) => !x.neutral).length]).filter(([, n]) => n)), null, 1));
}
