import test from 'node:test';
import assert from 'node:assert/strict';
import * as D from '../../src/orberad_documents/static/docsdrag.js';

test('drag payloads: the two kinds decode, anything foreign or malformed is null', () => {
  assert.deepEqual(D.decodeDrag('doc', { id: '101', label: 'x' }), { t: 'doc', id: '101' });
  assert.deepEqual(D.decodeDrag('agent-file', { ref: 'box1/fake-0a1b', path: 'out/report.pdf' }), {
    t: 'file',
    ref: 'box1/fake-0a1b',
    path: 'out/report.pdf',
  });
  for (const [kind, bad] of [
    ['doc', null],
    ['doc', {}],
    ['doc', { id: 101 }],
    ['doc', { id: '../x' }],
    ['doc', { id: 'a'.repeat(65) }],
    ['agent-file', { ref: 'nohost', path: 'a.pdf' }],
    ['agent-file', { ref: 'h/k', path: '' }],
    ['agent-file', { ref: 'h/k', path: 'a\u0000b' }],
    ['task', { id: '1' }],
  ])
    assert.equal(D.decodeDrag(kind, bad), null, `${kind} ${JSON.stringify(bad)}`);
});

test('drop decisions: a document goes to an agent, files go only to the archive zone', () => {
  const doc = { t: 'doc', id: '101' },
    file = { t: 'file', ref: 'h/k', path: 'a.pdf' };
  assert.deepEqual(D.dropAction(doc, { kind: 'agent', ref: 'h/k' }), {
    do: 'attach',
    id: '101',
    ref: 'h/k',
  });
  assert.equal(D.dropAction(doc, { kind: 'agent' }), null, 'an agent zone without a ref');
  assert.equal(D.dropAction(doc, { kind: 'archive' }), null, 'a document is not sent back');
  assert.deepEqual(D.dropAction(file, { kind: 'archive' }), {
    do: 'send',
    ref: 'h/k',
    path: 'a.pdf',
  });
  assert.equal(D.dropAction(file, { kind: 'agent', ref: 'h/k' }), null);
  assert.equal(D.dropAction(null, { kind: 'archive' }), null);
});

test('request bodies carry confirm; the file is forced for documents with no text', () => {
  assert.deepEqual(D.attachBody('h/k', false), { agent: 'h/k', with_file: false, confirm: true });
  assert.equal(D.attachBody('h/k', 1).with_file, true);
  assert.equal(D.forcedFile({ mime: 'image/jpeg' }), true);
  assert.equal(D.forcedFile({ mime: 'application/pdf', content_len: 0 }), true);
  assert.equal(D.forcedFile({ mime: 'application/pdf', content_len: 90 }), false);
  assert.equal(D.forcedFile(null), false);
  const prev = { sha256: 'a'.repeat(64) };
  const b = D.sendBody('h/k', 'out/r.pdf', prev, {
    title: ' Report ',
    tags: 'a, b,a,,',
    correspondent: ' ',
    create_missing: true,
    created: '2030-12-05',
  });
  assert.deepEqual(b, {
    agent: 'h/k',
    path: 'out/r.pdf',
    sha256: prev.sha256,
    title: 'Report',
    tags: ['a', 'b'],
    create_missing_tags: true,
    confirm: true,
    created: '2030-12-05',
  });
  assert.deepEqual(D.sendBody('h/k', 'p', prev, { title: 't', tags: ['x', ' x', 'y'] }).tags, [
    'x',
    'y',
  ]);
  assert.equal(D.sendReady(prev, { title: 'x' }), true);
  assert.equal(D.sendReady({ sha256: 'zz' }, { title: 'x' }), false);
  assert.equal(D.sendReady(prev, { title: '  ' }), false);
});

test('the task is asked for while it is pending or started, at most 60 times', () => {
  assert.equal(D.polling('pending', 0), true);
  assert.equal(D.polling('started', 59), true);
  assert.equal(D.polling('started', 60), false);
  assert.equal(D.polling('success', 0), false);
  assert.equal(D.polling('failure', 0), false);
});

test('grid keys stay inside the grid; sizes and names', () => {
  assert.equal(D.gridMove(0, 'l', 4, 10), 1);
  assert.equal(D.gridMove(1, 'h', 4, 10), 0);
  assert.equal(D.gridMove(1, 'j', 4, 10), 5);
  assert.equal(D.gridMove(5, 'k', 4, 10), 1);
  assert.equal(D.gridMove(0, 'k', 4, 10), 0);
  assert.equal(D.gridMove(9, 'l', 4, 10), 9);
  assert.equal(D.gridMove(8, 'j', 4, 10), 8);
  assert.equal(D.gridMove(0, 'j', 4, 0), -1);
  assert.equal(D.sizeText(500), '500 B');
  assert.equal(D.sizeText(2048), '2.0 KB');
  assert.equal(D.sizeText(5 * 1048576), '5.0 MB');
  assert.equal(D.sizeText(null), '');
  assert.equal(
    D.docLabel({ id: '305', title: 'Grooming invoice' }),
    'Grooming invoice',
    'never the id',
  );
  assert.equal(D.docLabel({ id: '305' }), 'Untitled document');
});

test('long press: fires once after 500 ms, a move past the slop cancels it', () => {
  const lp = D.createLongPress();
  lp.down(10, 10, 0);
  assert.equal(lp.tick(300), false);
  assert.equal(lp.tick(500), true);
  assert.equal(lp.tick(900), false);
  assert.equal(lp.up(), true);
  lp.down(10, 10, 0);
  lp.move(14, 12);
  assert.equal(lp.tick(600), true, 'inside the slop');
  lp.up();
  lp.down(10, 10, 0);
  lp.move(40, 10);
  assert.equal(lp.tick(600), false);
  assert.equal(lp.up(), false);
  lp.down(0, 0, 0);
  assert.equal(lp.up(), false, 'a short tap is not a long press');
});

test('the note of a list says when it was, or since when it is out of date', () => {
  const clock = (iso) => iso.slice(11, 16);
  assert.equal(D.staleText(null, '2030-06-01T12:00:00+00:00', clock), 'as of 12:00');
  assert.equal(
    D.staleText({ since: '2030-06-01T14:02:00+00:00' }, '2030-06-01T12:00:00+00:00', clock),
    'out of date since 14:02',
  );
  assert.equal(D.staleText(null, '', clock), '');
});
