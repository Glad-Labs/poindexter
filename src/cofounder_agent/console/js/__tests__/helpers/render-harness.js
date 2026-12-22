/* First-paint render harness for the console (node:test + node:vm, no
   install — CI runs these tests with no dependencies).

   The console has no build step: index.html loads plain scripts, then JSX that
   the vendored Babel compiles in the browser. This harness does the same thing
   in a vm realm — the script list is READ FROM index.html, so a script added
   there is loaded here too — against a stand-in React whose hooks return their
   initial state and whose effects never run. Calling the components top-down
   then yields exactly what the operator sees on first paint, as a tree whose
   text can be searched.

   Two knobs cover the states a first paint cannot reach on its own:

     resourceAction   an action folded into every useReducer's initial state.
                      Passing {type:'error', error} puts every polled resource
                      (PXR.usePolledResource) into the state it holds after a
                      rejected fetch: no data, an error, never loaded.
     mode             the App mode to render ('console' | 'trace' | 'map' |
                      'wall' | 'settings' | 'cofounder'), since the mode switch
                      is state and no click can be simulated.

   It is NOT a browser: no layout, no effects, no events. A panel that only
   breaks after a click or a fetch is out of its reach. */
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const CONSOLE_DIR = path.join(__dirname, '..', '..', '..');
const Babel = require(path.join(CONSOLE_DIR, 'js', 'vendor', 'babel.min.js'));

// Every local, non-vendor script index.html names, in document order.
function scriptList() {
  const html = fs.readFileSync(path.join(CONSOLE_DIR, 'index.html'), 'utf8');
  const out = [];
  const re = /<script\b[^>]*\bsrc="(js\/[^"]+)"[^>]*>/g;
  let m;
  while ((m = re.exec(html))) {
    if (!m[1].startsWith('js/vendor/')) out.push(m[1]);
  }
  if (out.length < 10)
    throw new Error(`index.html script scan found only ${out.length} scripts`);
  return out;
}

const _compiled = new Map();
function compiled(rel) {
  if (!_compiled.has(rel)) {
    const src = fs.readFileSync(path.join(CONSOLE_DIR, rel), 'utf8');
    _compiled.set(
      rel,
      rel.endsWith('.jsx')
        ? Babel.transform(src, { presets: ['react'], filename: rel }).code
        : src
    );
  }
  return _compiled.get(rel);
}

function makeLocalStorage(seed = {}) {
  const m = new Map(Object.entries(seed));
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

const FRAGMENT = Symbol('fragment');

// The stand-in React. Hooks hand back initial state and inert setters; effects
// are dropped. `opts.mode` swaps the App's initial 'console' mode.
function fakeReact(opts) {
  const lazy = (v) => (typeof v === 'function' ? v() : v);
  return {
    Fragment: FRAGMENT,
    createElement: (type, props, ...children) => ({
      $el: true,
      type,
      props: props || {},
      children,
    }),
    useState: (init) => {
      const v = lazy(init);
      return [opts.mode && v === 'console' ? opts.mode : v, () => {}];
    },
    useReducer: (reducer, init) => [
      opts.resourceAction ? reducer(init, opts.resourceAction) : init,
      () => {},
    ],
    useEffect: () => {},
    useLayoutEffect: () => {},
    useRef: (v) => ({ current: v }),
    useMemo: (f) => f(),
    useCallback: (f) => f,
    memo: (c) => c,
  };
}

// Expand an element tree by calling every function component. Returns
// {text, html}: `text` is every rendered string/number leaf joined by spaces,
// `html` adds class names and dangerouslySetInnerHTML payloads.
function expand(node, out) {
  if (node == null || node === false || node === true) return;
  if (typeof node === 'string' || typeof node === 'number') {
    out.text.push(String(node));
    return;
  }
  if (Array.isArray(node)) {
    node.forEach((n) => expand(n, out));
    return;
  }
  if (!node.$el) {
    throw new Error(
      'render harness: a non-element object was rendered as a child: ' +
        JSON.stringify(node).slice(0, 120)
    );
  }
  const kids = node.children.length > 0 ? node.children : node.props.children;
  if (typeof node.type === 'function') {
    const props =
      node.children.length > 0
        ? {
            ...node.props,
            children:
              node.children.length === 1 ? node.children[0] : node.children,
          }
        : node.props;
    expand(node.type(props), out);
    return;
  }
  if (typeof node.type === 'string') {
    if (node.props.className) out.classes.push(String(node.props.className));
    for (const attr of ['title', 'placeholder', 'aria-label', 'value']) {
      const v = node.props[attr];
      if (typeof v === 'string' || typeof v === 'number')
        out.text.push(String(v));
    }
    const raw = node.props.dangerouslySetInnerHTML;
    if (raw && raw.__html != null) out.text.push(String(raw.__html));
  }
  expand(kids, out);
}

/* Boot the console in a fresh vm realm and render <App/> once.
     live            true → a browser (window.location set); false → the
                     window.PX_API_LIVE=false mock page seam.
     ls              localStorage seed (px_client_id / px_client_secret …).
     resourceAction  see the header.
     mode            see the header.
     fetch           the realm's fetch; defaults to one that always rejects. */
function boot({
  live = true,
  ls = {},
  resourceAction = null,
  mode = null,
  fetch = async () => {
    throw new TypeError('Failed to fetch');
  },
} = {}) {
  let rootElement = null;
  const sandbox = {
    console: { info() {}, warn() {}, error() {}, log() {}, debug() {} },
    setTimeout: () => 0,
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
    URLSearchParams,
    AbortController,
    TextDecoder,
    performance,
    fetch,
    localStorage: makeLocalStorage(ls),
    location: { hostname: 'localhost', hash: '', href: 'http://localhost/' },
    navigator: { userAgent: 'node' },
    addEventListener: () => {},
    removeEventListener: () => {},
    document: {
      getElementById: () => ({}),
      addEventListener: () => {},
      removeEventListener: () => {},
    },
    ReactDOM: {
      createRoot: () => ({
        render: (el) => {
          rootElement = el;
        },
      }),
      createPortal: (el) => el,
    },
  };
  if (!live) sandbox.PX_API_LIVE = false;
  sandbox.React = fakeReact({ resourceAction, mode });
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  for (const rel of scriptList()) {
    vm.runInContext(compiled(rel), sandbox, { filename: rel });
  }
  if (!rootElement)
    throw new Error('render harness: app.jsx never called createRoot.render');

  const render = (el) => {
    const out = { text: [], classes: [] };
    expand(el, out);
    return { text: out.text.join(' '), classes: out.classes.join(' ') };
  };
  return {
    sandbox,
    PX: sandbox.PX,
    rootElement,
    render,
    // Render the whole app (first paint).
    renderApp: () => render(rootElement),
    // Render one global component by name with props, e.g. a drawer.
    renderComponent: (name, props) => {
      const C = vm.runInContext(name, sandbox);
      return render({ $el: true, type: C, props: props || {}, children: [] });
    },
  };
}

// Every string leaf of a seed value that is long enough to be distinctive
// (a post title, a log line), for "none of this may reach the screen" checks.
function seedStrings(value, minLen = 14) {
  const out = new Set();
  const walk = (v) => {
    if (typeof v === 'string') {
      if (v.length >= minLen) out.add(v);
    } else if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === 'object') Object.values(v).forEach(walk);
  };
  walk(value);
  return [...out];
}

module.exports = { boot, seedStrings, scriptList, CONSOLE_DIR };
