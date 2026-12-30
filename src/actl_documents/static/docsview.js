// The Documents view (the page, and the "Docs" tab of the planner): search, facets, a grid or list
// of cards, more on request.
import { button, clear, clock, debounce, h, isPhone, load, save } from './dom.js';
import { errText } from './api.js';
import { card } from './cards.js';
import { gridMove, staleText } from './docsdrag.js';
import { attachSheet } from './attach.js';
import { noSource, pickAgent, previewSheet } from './sheets.js';

const LIMIT = '48';
const FACETS = [
  ['tag', 'Tag', 'tags'],
  ['correspondent', 'Correspondent', 'correspondents'],
  ['type', 'Type', 'types'],
];

/** The query of the server from what is chosen. */
function queryOf(st) {
  const query = new URLSearchParams({ limit: LIMIT });
  for (const key of ['q', 'tag', 'correspondent', 'type', 'from', 'to'])
    if (st[key]) query.set(key, st[key]);
  if (st.linked) query.set('linked', '1');
  return query;
}

// The filters that fold behind "Filters" on a phone: everything but the search.
const FOLDED = ['tag', 'correspondent', 'type', 'from', 'to', 'linked'];
/** How many of the folded filters are set. */
export const activeFilters = (st) => FOLDED.filter((key) => !!st[key]).length;

/** The "Filters" button of a phone: opens the folded filters, marked when some are set. */
function foldButton(view, rest) {
  const mark = h('span', { class: 'dfold-mark', 'data-testid': 'docs-filters-mark' });
  const fold = h(
    'button',
    {
      type: 'button',
      class: 'btn dfold',
      'data-testid': 'docs-filters',
      'aria-expanded': 'false',
      onclick: () => {
        const open = rest.classList.toggle('dopen');
        fold.setAttribute('aria-expanded', String(open));
      },
    },
    h('span', { text: 'Filters' }),
    mark,
  );
  view.marked = () => {
    const n = activeFilters(view.st);
    mark.textContent = n ? String(n) : '';
    mark.hidden = !n;
    fold.classList.toggle('on', n > 0);
    fold.setAttribute('aria-label', n ? `Filters, ${n} set` : 'Filters');
  };
  view.marked();
  return fold;
}

function controls(view) {
  const { st } = view;
  const change = (key, value) => {
    st[key] = value;
    view.marked?.();
    view.reload();
  };
  const search = h('input', {
    type: 'search',
    class: 'dsearch',
    placeholder: 'Search documents',
    'aria-label': 'Search documents',
    'data-testid': 'docs-q',
  });
  const later = debounce(() => view.load(), 300);
  search.addEventListener('input', () => {
    st.q = search.value;
    view.blank(); // the old answer does not stay under the new words
    later();
  });
  view.later = later;
  view.search = search;
  view.facets = FACETS.map(([key, label]) =>
    h(
      'select',
      {
        class: 'dfacet',
        'aria-label': label,
        'data-testid': `docs-${key}`,
        onchange: (e) => change(key, e.target.value),
      },
      h('option', { value: '', text: label }),
    ),
  );
  const date = (key, label) =>
    h(
      'label',
      { class: 'ddate' },
      h('span', { text: label }),
      h('input', {
        type: 'date',
        'aria-label': `${label} date`,
        'data-testid': `docs-${key}`,
        onchange: (e) => change(key, e.target.value),
      }),
    );
  const linked = h(
    'label',
    { class: 'check dlinked' },
    h('input', {
      type: 'checkbox',
      'data-testid': 'docs-linked',
      onchange: (e) => change('linked', e.target.checked),
    }),
    h('span', { text: 'Given to agents' }),
  );
  view.toggle = button('', () => view.flip(), {
    class: 'dlayout',
    'data-testid': 'docs-layout',
  });
  const again = button('⟳', () => view.load(), {
    class: 'icon-btn quiet dagain',
    'aria-label': 'Load again',
  });
  const rest = h(
    'div',
    { class: 'dfilters-rest', 'data-testid': 'docs-filters-rest' },
    view.facets,
    date('from', 'From'),
    date('to', 'To'),
    linked,
    view.toggle,
  );
  return h('div', { class: 'dfilters' }, search, foldButton(view, rest), again, rest);
}

async function fillFacets(view) {
  let meta;
  try {
    meta = await view.ctx.client.meta();
  } catch {
    return; // the list says what is wrong
  }
  FACETS.forEach(([, , field], i) => {
    const select = view.facets[i];
    for (const row of meta[field] || [])
      select.append(h('option', { value: row.name, text: row.name }));
  });
}

/** One view of the page. */
class Documents {
  constructor(ctx, status) {
    this.ctx = ctx;
    this.report = status;
    this.st = { q: '', tag: '', correspondent: '', type: '', from: '', to: '', linked: false };
    this.list = load('view', 'grid') === 'list';
    this.docs = [];
    this.sel = 0;
    this.gen = 0;
    this.next = null;
    this.note = h('p', { class: 'dnote muted', role: 'status', 'data-testid': 'docs-note' });
    this.grid = h('div', { class: 'dgrid', role: 'list', 'data-testid': 'docs-grid' });
    this.state = h('div', { class: 'dstate' });
    this.more = button('More', () => this.load(true), {
      class: 'dmore-page',
      'data-testid': 'docs-more',
      hidden: true,
    });
    this.head = h('header', { class: 'dhead' }, !status && h('h1', { text: 'Documents' }));
    this.el = h(
      'section',
      { class: 'docs', 'data-testid': 'docs-tab' },
      this.head,
      this.note,
      this.state,
      this.grid,
      this.more,
    );
  }

  async start() {
    say(this, 'Loading…');
    try {
      const status = await this.ctx.loadStatus(true);
      if (!status.source) return say(this, noSource(status), 'dempty');
    } catch (error) {
      return failed(this, error, () => this.start());
    }
    this.head.append(controls(this));
    this.layout();
    fillFacets(this);
    this.load();
  }

  /** Nothing of the last answer stays. */
  blank() {
    this.gen++;
    this.docs = [];
    this.next = null;
    this.more.hidden = true;
    this.grid.replaceChildren();
    this.note.textContent = '';
    say(this, 'Loading…');
  }
  reload() {
    this.sel = 0;
    this.blank();
    this.load();
  }

  /** `add`: the next page under the ones shown. */
  async load(add = false) {
    if (!this.search) return this.start();
    const mine = ++this.gen;
    const query = queryOf(this.st);
    if (add && this.next) query.set('cursor', this.next);
    this.more.disabled = true;
    try {
      const answer = await this.ctx.client.docs(query);
      if (mine !== this.gen) return;
      if (!answer.docs) {
        this.blank();
        return say(this, noSource(answer), 'dempty');
      }
      this.docs = add ? [...this.docs, ...answer.docs] : answer.docs;
      this.next = answer.next;
      this.showNote(answer);
      this.draw();
    } catch (error) {
      if (mine !== this.gen) return;
      if (add) this.ctx.toast(errText(error), { tone: 'error' });
      else {
        this.blank();
        failed(this, error, () => this.reload());
      }
    } finally {
      this.more.disabled = false;
    }
  }

  showNote(answer) {
    const total = answer.total ?? null;
    const count = total === null ? '' : `${total} document${total === 1 ? '' : 's'}`;
    const age = staleText(answer.stale, answer.as_of, clock);
    this.note.textContent = [count, age].filter(Boolean).join(' · ');
    this.note.classList.toggle('dstale', !!answer.stale);
    this.report?.(age, !!answer.stale);
  }

  draw() {
    this.sel = Math.min(this.sel, Math.max(0, this.docs.length - 1));
    clear(
      this.grid,
      this.docs.map((d) => card(this.ctx, d)),
    );
    this.cards().forEach((el, i) => {
      el.classList.toggle('sel', i === this.sel);
      el.addEventListener('focus', () => this.select(i));
    });
    this.more.hidden = !this.next;
    clear(
      this.state,
      !this.docs.length && h('p', { class: 'dempty', text: 'No documents match.' }),
    );
  }

  cards() {
    return [...this.grid.children];
  }
  select(i) {
    this.sel = i;
    this.cards().forEach((el, n) => el.classList.toggle('sel', n === i));
  }
  layout() {
    const list = this.list || isPhone();
    this.grid.classList.toggle('list', list);
    this.toggle.textContent = this.list ? 'Grid' : 'List';
    this.toggle.hidden = isPhone();
  }
  flip() {
    this.list = !this.list;
    save('view', this.list ? 'list' : 'grid');
    this.layout();
  }

  /** How many cards stand in the first row. */
  columns() {
    const cards = this.cards();
    return Math.max(1, cards.filter((el) => el.offsetTop === cards[0]?.offsetTop).length);
  }

  run(key) {
    if (key === '/') return this.search?.focus();
    if (key === 't' && this.search) return this.flip();
    if (key === 'r') return this.load();
    const list = this.grid.classList.contains('list');
    if ('jk'.includes(key) || (!list && 'hl'.includes(key))) {
      this.select(gridMove(this.sel, key, this.columns(), this.docs.length));
      const el = this.cards()[this.sel];
      el?.focus();
      el?.scrollIntoView({ block: 'nearest' });
      return;
    }
    const doc = this.docs[this.sel];
    if (!doc) return;
    if (key === 'Enter') previewSheet(this.ctx, doc.id);
    if (key === 'a')
      pickAgent(this.ctx, 'Give to which agent?').then(
        (ref) => ref && attachSheet(this.ctx, doc.id, ref, 'key'),
      );
  }
}

const say = (view, text, cls = 'muted') => clear(view.state, h('p', { class: cls, text }));
function failed(view, error, again) {
  say(view, errText(error), 'derr');
  view.state.append(button('Try again', again, { class: 'dretry' }));
}

/** The ViewFactory of the page and of the planner's tab (which gives its own title and a
 *  `status(text, stale)`). */
export const createDocuments = (ctx) => (root, _params, api) => {
  const view = new Documents(ctx, api?.status);
  root.append(view.el);
  const refresh = debounce(() => view.search && view.load(), 300);
  const off = ctx.sdk.events.on('x.documents.links', refresh);
  const media = matchMedia('(max-width: 719px)');
  const relayout = () => view.search && view.layout();
  media.addEventListener('change', relayout);
  ctx.shown = view;
  view.start();
  return {
    update() {},
    focus: () => view.search?.focus(),
    destroy() {
      view.gen++;
      view.later?.cancel();
      refresh.cancel();
      off();
      media.removeEventListener('change', relayout);
      view.el.remove();
      if (ctx.shown === view) ctx.shown = null;
    },
  };
};
