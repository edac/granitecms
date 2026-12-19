/* GraniteCMS admin: shared helpers and Alpine components. */
(function () {
  'use strict';
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const G = (window.Granite = {});

  // ---- network ------------------------------------------------------------
  G.api = async function (url, opts = {}) {
    const init = {
      method: opts.method || 'POST',
      headers: { 'X-CSRFToken': csrf, Accept: 'application/json' },
      credentials: 'same-origin',
    };
    if (opts.form) init.body = opts.form;
    else if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let response;
    try {
      response = await fetch(url, init);
    } catch (e) {
      throw new Error('Could not reach the server. Check your connection and try again.');
    }
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : {}; } catch (e) { /* not JSON */ }
    if (!response.ok) throw new Error((data && data.error) || `The request failed (${response.status}).`);
    return data || {};
  };

  G.debounce = function (fn, wait) {
    let timer;
    const wrapped = function (...args) {
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(this, args), wait);
    };
    wrapped.cancel = () => clearTimeout(timer);
    return wrapped;
  };

  G.icon = (name, cls = '') => `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
  G.uid = () => 'b_' + Math.random().toString(36).slice(2, 10);
  G.clone = (value) => JSON.parse(JSON.stringify(value));
  G.isDark = () => document.documentElement.dataset.theme === 'dark';

  // ---- toasts -------------------------------------------------------------
  G.toast = function (message, type = 'info', timeout) {
    const store = window.Alpine && Alpine.store('toasts');
    if (store) store.push(message, type, timeout);
  };

  // A modal <dialog> sits in the browser's top layer, above everything else on the page.
  // Keep the toast list inside the top-most open modal so messages are never hidden behind it.
  G.raiseToasts = function () {
    const list = document.querySelector('.toasts');
    if (!list) return;
    if (!G.toastHome) G.toastHome = list.parentNode;
    const modals = [...document.querySelectorAll('dialog[open]')].filter((d) => d.matches(':modal'));
    const host = modals.length ? modals[modals.length - 1] : G.toastHome;
    if (list.parentNode !== host) host.appendChild(list);
  };
  document.addEventListener('close', () => setTimeout(G.raiseToasts), true);

  // ---- confirm dialog -----------------------------------------------------
  G.confirm = function (message, opts = {}) {
    const dialog = document.getElementById('confirm-dialog');
    dialog.querySelector('[data-title]').textContent = opts.title || 'Are you sure?';
    dialog.querySelector('[data-message]').textContent = message;
    const ok = dialog.querySelector('[data-ok]');
    ok.textContent = opts.confirmLabel || 'Confirm';
    ok.className = 'btn ' + (opts.danger === false ? 'btn-primary' : 'btn-danger-solid');
    return new Promise((resolve) => {
      const done = () => { dialog.removeEventListener('close', done); resolve(dialog.returnValue === 'ok'); };
      dialog.addEventListener('close', done);
      dialog.returnValue = '';
      dialog.showModal();
    });
  };

  document.addEventListener('submit', async (event) => {
    const form = event.target;
    if (!form.dataset || !form.dataset.confirm || form.dataset.confirmed) return;
    event.preventDefault();
    const yes = await G.confirm(form.dataset.confirm, {
      title: form.dataset.confirmTitle, confirmLabel: form.dataset.confirmLabel || 'Delete',
      danger: form.dataset.confirmDanger !== 'false',
    });
    if (yes) { form.dataset.confirmed = '1'; form.submit(); }
  }, true);

  document.body.addEventListener('htmx:configRequest', (event) => {
    event.detail.headers['X-CSRFToken'] = csrf;
  });

  // ---- code editor (CodeMirror 5) -----------------------------------------
  G.code = function (host, opts = {}) {
    if (!CodeMirror.modes.htmljinja) {
      // HTML highlighting with Jinja tags and expressions layered on top.
      CodeMirror.defineMode('htmljinja', (config) => CodeMirror.overlayMode(
        CodeMirror.getMode(config, 'htmlmixed'), CodeMirror.getMode(config, 'jinja2')));
    }
    const mode = opts.mode === 'css' ? 'css' : opts.mode === 'javascript' ? 'javascript' : 'htmljinja';
    const editor = CodeMirror(host, {
      value: opts.value || '', mode, lineNumbers: opts.lineNumbers !== false,
      theme: G.isDark() ? 'material-darker' : 'default', tabSize: 2, indentUnit: 2,
      indentWithTabs: false, lineWrapping: opts.wrap !== false, autoCloseBrackets: true,
      matchBrackets: true, styleActiveLine: true,
      readOnly: !!opts.readOnly, viewportMargin: opts.inline ? Infinity : 10,
      extraKeys: {
        Tab: (cm) => cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection('  ', 'end'),
        'Shift-Tab': (cm) => cm.indentSelection('subtract'),
      },
    });
    if (opts.onChange) editor.on('change', () => opts.onChange(editor.getValue()));
    setTimeout(() => editor.refresh(), 30);
    return editor;
  };

  // ---- rich text (Quill) --------------------------------------------------
  G.rich = function (host, opts = {}) {
    const mount = document.createElement('div');
    host.classList.add('rich');
    host.appendChild(mount);
    const quill = new Quill(mount, {
      theme: 'snow',
      modules: { toolbar: {
        container: [[{ header: [2, 3, 4, false] }], ['bold', 'italic', 'underline', 'link'],
          [{ list: 'ordered' }, { list: 'bullet' }], ['blockquote', 'code-block', 'image'], ['clean']],
        handlers: { image: async () => {  // from the media library, not pasted in as data
          const at = (quill.getSelection(true) || { index: quill.getLength() }).index;
          const item = await G.pickMedia({ images: true });
          if (!item) return;
          quill.insertEmbed(at, 'image', G.mediaUrl(item.filename), 'user');
          quill.setSelection(at + 1, 0, 'silent');
        } },
      } },
    });
    if (opts.value) quill.clipboard.dangerouslyPasteHTML(opts.value);
    quill.history.clear();
    quill.on('text-change', (delta, old, source) => {
      if (source !== 'user' || !opts.onChange) return;
      const html = quill.getLength() <= 1 ? '' : quill.getSemanticHTML().replace(/&nbsp;/g, ' ');
      opts.onChange(html);
    });
    return quill;
  };

  // ---- preview scaling ----------------------------------------------------
  // Shows an iframe at a virtual viewport width (e.g. 1280px) scaled down to fit
  // its stage, so a "desktop" preview really uses the desktop layout.
  G.fitFrame = function (stage, frame, targetWidth, onScale) {
    const holder = document.createElement('div');
    holder.className = 'preview-holder';
    frame.parentNode.insertBefore(holder, frame);
    holder.appendChild(frame);
    const apply = () => {
      const style = getComputedStyle(stage);
      const w = stage.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const h = stage.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      if (w <= 50 || h <= 50) return;
      const width = Math.max(320, Math.round(targetWidth(w)));
      const scale = Math.min(1, w / width);
      holder.style.width = Math.floor(width * scale) + 'px';
      holder.style.height = h + 'px';
      frame.style.width = width + 'px';
      frame.style.height = Math.ceil(h / scale) + 'px';
      frame.style.transform = scale < 1 ? `scale(${scale})` : 'none';
      if (onScale) onScale(scale, width);
    };
    new ResizeObserver(apply).observe(stage);
    apply();
    return apply;
  };

  // ---- isolated preview ---------------------------------------------------
  // Preview frames are sandboxed: this page cannot reach into them and they cannot reach
  // into this page. The script the server adds to preview pages acts on these messages.
  G.preview = {
    base: document.documentElement.dataset.previewBase || '/preview/site',
    url(path, themeId) { return this.base + (path || '/') + (themeId ? '?theme=' + themeId : ''); },
    post(frame, message) { try { frame.contentWindow.postMessage(message, '*'); } catch (e) { /* best-effort */ } },
    reload(frame) { this.post(frame, { type: 'granite:reload' }); },
  };

  // ---- media picker -------------------------------------------------------
  G.pickMedia = function (opts = {}) {
    return new Promise((resolve) => {
      window.dispatchEvent(new CustomEvent('granite:pick-media', { detail: { opts, resolve } }));
    });
  };
  G.mediaUrl = (value) => !value ? '' : (/^(\/|https?:|data:)/.test(value) ? value : '/media/' + value);
  G.fileSize = (n) => n < 1024 ? n + ' B' : n < 1048576 ? (n / 1024).toFixed(1) + ' KB' : (n / 1048576).toFixed(1) + ' MB';

  // ---- Alpine -------------------------------------------------------------
  document.addEventListener('alpine:init', () => {
    Alpine.store('toasts', {
      items: [],
      push(message, type = 'info', timeout) {
        const id = Date.now() + Math.random();
        this.items.push({ id, message, type });
        G.raiseToasts();
        setTimeout(() => this.dismiss(id), timeout || (type === 'error' ? 9000 : 4500));
      },
      dismiss(id) { this.items = this.items.filter((t) => t.id !== id); },
    });
    (window.__flashes || []).forEach(([type, message]) => Alpine.store('toasts').push(message, type));

    Alpine.data('shell', () => ({
      collapsed: localStorage.getItem('granite.sidebar') === '1',
      dark: G.isDark(),
      toggleSidebar() {
        this.collapsed = !this.collapsed;
        localStorage.setItem('granite.sidebar', this.collapsed ? '1' : '0');
        window.dispatchEvent(new Event('resize'));
      },
      toggleTheme() {
        this.dark = !this.dark;
        document.documentElement.dataset.theme = this.dark ? 'dark' : 'light';
        localStorage.setItem('granite.theme', this.dark ? 'dark' : 'light');
        document.querySelectorAll('.CodeMirror').forEach((el) =>
          el.CodeMirror.setOption('theme', this.dark ? 'material-darker' : 'default'));
      },
    }));

    Alpine.data('palette', (commands) => ({
      query: '', active: 0, remote: [], commands,
      init() {
        window.addEventListener('keydown', (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); this.open(); }
        });
        this.search = G.debounce(async () => {
          const q = this.query.trim();
          if (q.length < 2) { this.remote = []; return; }
          try {
            const res = await fetch('/search.json?q=' + encodeURIComponent(q), { headers: { Accept: 'application/json' } });
            if (res.ok && q === this.query.trim()) this.remote = (await res.json()).results;
          } catch (e) { /* palette search is best-effort */ }
        }, 160);
      },
      open() {
        this.query = ''; this.active = 0; this.remote = [];
        this.$root.showModal();
        this.$nextTick(() => this.$refs.input.focus());
      },
      get results() {
        const q = this.query.trim().toLowerCase();
        const local = this.commands.filter((c) => !q || c.title.toLowerCase().includes(q));
        return [...this.remote, ...local];
      },
      groupLabel(index) {
        const list = this.results;
        return index === 0 || list[index - 1].group !== list[index].group ? list[index].group : '';
      },
      move(step) {
        const n = this.results.length;
        if (!n) return;
        this.active = (this.active + step + n) % n;
        this.$nextTick(() => this.$root.querySelector('.palette-item.is-active')?.scrollIntoView({ block: 'nearest' }));
      },
      go(item) {
        item = item || this.results[this.active];
        if (item) window.location.href = item.url;
      },
    }));

    Alpine.data('mediaPicker', () => ({
      items: [], query: '', loading: false, uploading: false, resolve: null, kind: '',
      init() {
        window.addEventListener('granite:pick-media', (event) => {
          this.resolve = event.detail.resolve;
          this.kind = event.detail.opts.kind || (event.detail.opts.images ? 'image' : '');
          this.query = '';
          this.$root.showModal();
          this.load();
        });
        this.$root.addEventListener('close', () => { if (this.resolve) { this.resolve(null); this.resolve = null; } });
        this.search = G.debounce(() => this.load(), 200);
      },
      async load() {
        this.loading = true;
        try {
          const params = new URLSearchParams({ q: this.query });
          if (this.kind) params.set('kind', this.kind);
          const res = await fetch('/media-library/list.json?' + params, { headers: { Accept: 'application/json' } });
          this.items = (await res.json()).items;
        } catch (e) { G.toast('Could not load the media library.', 'error'); }
        this.loading = false;
      },
      choose(item) {
        const resolve = this.resolve;
        this.resolve = null;
        this.$root.close();
        if (resolve) resolve(item);
      },
      async upload(files) {
        if (!files || !files.length) return;
        const form = new FormData();
        [...files].forEach((f) => form.append('files', f));
        this.uploading = true;
        try {
          const data = await G.api('/media-library/upload', { form });
          if (data.rejected && data.rejected.length) G.toast('Not uploaded: ' + data.rejected.join(', '), 'warning');
          if (data.cleaned && data.cleaned.length) G.toast('Scripts were removed from: ' + data.cleaned.join(', '), 'info');
          await this.load();
        } catch (e) { G.toast(e.message, 'error'); }
        this.uploading = false;
      },
    }));

    // Generic full-height code editor for layouts, partials and stylesheets.
    Alpine.data('codeAsset', (config) => ({
      name: config.name, enabled: config.enabled, isDefault: config.isDefault,
      dirty: false, saving: false, previewPath: config.previewPath, showHistory: false,
      init() {
        this.editor = G.code(this.$refs.code, { mode: config.mode, value: config.source, readOnly: !config.canEdit,
          onChange: () => { this.dirty = true; } });
        G.fitFrame(this.$refs.stage, this.$refs.preview, (w) => Math.max(1280, w));
        window.addEventListener('keydown', (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); this.save(); }
        });
        window.addEventListener('beforeunload', (e) => { if (this.dirty) { e.preventDefault(); e.returnValue = ''; } });
      },
      get previewUrl() { return G.preview.url(this.previewPath, config.themeId); },
      async save() {
        if (this.saving || !config.canEdit) return;
        this.saving = true;
        try {
          const data = await G.api(config.saveUrl, { body: {
            name: this.name, source: this.editor.getValue(), enabled: this.enabled, is_default: this.isDefault } });
          this.name = data.name;
          this.dirty = false;
          G.toast('Saved.', 'success', 1800);
          G.preview.reload(this.$refs.preview);
        } catch (e) { G.toast(e.message, 'error'); }
        this.saving = false;
      },
      async restore(id) {
        if (!(await G.confirm('The current source will be replaced by this version. The current version stays in the history.',
          { title: 'Restore this version?', confirmLabel: 'Restore', danger: false }))) return;
        try {
          await G.api(config.restoreUrl.replace(/0$/, id));
          this.dirty = false;
          window.location.reload();
        } catch (e) { G.toast(e.message, 'error'); }
      },
    }));
  });
})();
