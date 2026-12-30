// The plugin's routes and the sentences for their errors, in one place.
const BASE = '/api/x/documents/';
const enc = encodeURIComponent;

export function createClient(sdk) {
  const get = (path, query) => sdk.api.get(BASE + path, query);
  // the server knows two proofs of a person: a drop or a finger counts as a click
  const post = (path, body, via = 'click') =>
    sdk.api.post(BASE + path, body, { via: via === 'key' ? 'key' : 'click' });
  return {
    status: () => get('status'),
    docs: (query) => sdk.api.get(BASE + 'docs?' + query.toString()),
    meta: () => get('meta'),
    doc: (id) => get(`docs/${enc(id)}`),
    text: (id, offset, limit) => get(`docs/${enc(id)}/text`, { offset, limit }),
    thumbSrc: (id) => `${BASE}docs/${enc(id)}/thumb`,
    links: (agent) => get('links', { agent }),
    agentFiles: (agent) => get('agents/files', { agent }),
    task: (id) => get(`tasks/${enc(id)}`),
    attach: (id, body, via) => post(`docs/${enc(id)}/attach`, body, via),
    unlink: (agent, id, via) => post('unlink', { agent, id }, via),
    preview: (agent, path, via) => post('agents/preview', { agent, path }, via),
    send: (body, via) => post('agents/send', body, via),
    /** Core's own route: a message to the agent with the files just given. */
    message: (ref, text, files, via) =>
      sdk.api.post(
        `/api/agents/${ref}/send`,
        { text, attachments: files.map(({ rel, mime, bytes }) => ({ rel, mime, bytes })) },
        { via: via === 'key' ? 'key' : 'click' },
      ),
  };
}

/** The sentence for a failed call. */
export function errText(error) {
  if (error?.code === 'viewer') return 'Not available on this device.';
  if (error?.code === 'unavailable') return 'Your archive cannot be reached right now.';
  return error?.message || 'Something went wrong.';
}
