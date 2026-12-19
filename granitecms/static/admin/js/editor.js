/* GraniteCMS page editor: block outline, inspector, live preview, code mode. */
document.addEventListener('alpine:init', () => {
  const G = window.Granite;
  const STATUS = { draft: 'Draft', published: 'Published', changed: 'Unpublished changes' };

  Alpine.data('pageEditor', (state) => ({
    page: state.page, status: state.status, path: state.path, isHome: state.is_home,
    blockTypes: state.block_types, layouts: state.layouts, parents: state.parents,
    tables: state.tables, partials: state.partials, links: state.links, urls: state.urls,
    canEdit: state.can_edit,
    selectedId: null, tab: 'page', device: 'desktop',
    dirty: false, saving: false, savedAt: null, saveError: '', rendering: false,
    errors: [], history: [], rowId: null, pickerParent: null, pickerQuery: '', zoom: '',

    init() {
      this.page.parent_id = this.page.parent_id || 0;
      this.page.layout_id = this.page.layout_id || 0;
      this.page.table_id = this.page.table_id || 0;
      if (this.collectionTable && this.collectionTable.rows.length) this.rowId = this.collectionTable.rows[0].id;
      if (this.page.mode === 'blocks' && this.page.blocks.length) {
        this.tab = 'block';
        this.selectedId = this.page.blocks[0].id;
      }
      this.sourceEditor = G.code(this.$refs.source, { mode: 'jinja2', value: this.page.source, readOnly: !this.canEdit,
        onChange: (v) => { this.page.source = v; this.touch(); } });
      this.cssEditor = G.code(this.$refs.css, { mode: 'css', value: this.page.css, lineNumbers: false, readOnly: !this.canEdit,
        onChange: (v) => { this.page.css = v; this.touch(); } });
      this.headEditor = G.code(this.$refs.head, { mode: 'jinja2', value: this.page.meta.head, lineNumbers: false,
        readOnly: !this.canEdit, onChange: (v) => { this.page.meta.head = v; this.touch(); } });
      this.$watch('tab', () => this.$nextTick(() => { this.cssEditor.refresh(); this.headEditor.refresh(); }));

      this.schedulePreview = G.debounce(() => this.refreshPreview(), 350);
      this.scheduleAutosave = G.debounce(() => { if (this.dirty) this.save({ autosave: true }); }, 6000);
      this.scheduleOutline = G.debounce(() => this.renderOutline(), 250);

      window.addEventListener('message', (event) => {
        if (event.source !== this.$refs.frame.contentWindow) return;
        const data = event.data || {};
        if (data.type === 'granite:select' && this.page.mode === 'blocks') this.select(String(data.id), true);
        else if (data.type === 'granite:scrolled') this._scroll = Math.max(0, Number(data.y) || 0);
        else if (data.type === 'granite:blocked' && !this.errors.some((e) => e.where === 'Preview only')) {
          this.errors = this.errors.concat([{ where: 'Preview only', message:
            'A script on this page was stopped because the preview is isolated from the CMS (for example, it used browser storage or cookies). It will run normally on the exported site.' }]);
        }
      });
      window.addEventListener('beforeunload', (event) => {
        if (this.dirty) { event.preventDefault(); event.returnValue = ''; }
      });
      this.$refs.frame.addEventListener('load', () => {
        if (this._scroll) G.preview.post(this.$refs.frame, { type: 'granite:scroll', y: this._scroll });
        this.highlight(false);
      });
      const widths = { tablet: 820, phone: 390 };
      this.fit = G.fitFrame(this.$refs.stage, this.$refs.frame,
        // Desktop: a 1280px viewport, but never shrunk below half size.
        (w) => widths[this.device] || Math.max(w, Math.min(1280, w * 2)),
        (scale, width) => { this.zoom = scale < 1 ? `${width}px at ${Math.round(scale * 100)}%` : `${width}px`; });
      this.$watch('device', () => this.fit());
      this.renderOutline();
      this.refreshPreview();
    },

    // ---- derived state ------------------------------------------------------
    get statusLabel() { return STATUS[this.status] || this.status; },
    get saveLabel() {
      if (!this.canEdit) return 'Read-only';
      if (this.saving) return 'Saving…';
      if (this.saveError) return 'Not saved';
      if (this.dirty) return 'Unsaved changes';
      return this.savedAt ? 'Saved ' + this.savedAt : '';
    },
    get viewUrl() {
      return this.urls.view + this.path.replace('{row}/', '');
    },
    get selected() { const hit = this.find(this.selectedId); return hit ? hit.block : null; },
    get collectionTable() { return this.tables.find((t) => t.id === this.page.table_id) || null; },
    get pickerGroups() {
      const q = this.pickerQuery.trim().toLowerCase();
      const groups = {};
      Object.values(this.blockTypes).forEach((t) => {
        if (q && !(t.label + ' ' + t.description).toLowerCase().includes(q)) return;
        (groups[t.category] = groups[t.category] || []).push(t);
      });
      return ['Layout', 'Content', 'Social', 'Dynamic', 'Components'].filter((n) => groups[n]).map((n) => ({ name: n, items: groups[n] }));
    },
    tableBySlug(slug) { return this.tables.find((t) => t.slug === slug) || null; },
    typeOf(block) {
      return this.blockTypes[block.type] || { label: 'Missing component', icon: 'alert', fields: [], container: !!block.children,
        description: block.type, defaults: {}, summary_key: '' };
    },
    fields(group) {
      if (!this.selected) return [];
      return this.typeOf(this.selected).fields.filter((f) => (f.group || 'main') === group);
    },
    val(field) {
      const props = this.selected ? this.selected.props : {};
      return props[field.key] !== undefined ? props[field.key] : (field.default !== undefined ? field.default : '');
    },
    hex(value) { const m = /^#([0-9a-f]{6})([0-9a-f]{2})?$/i.exec((value || '').trim()); return m ? '#' + m[1] : '#ffffff'; },
    when(iso) { return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }); },

    // ---- block tree ---------------------------------------------------------
    find(id, list, parent) {
      list = list || this.page.blocks;
      for (let index = 0; index < list.length; index++) {
        const block = list[index];
        if (block.id === id) return { block, list, index, parent: parent || null };
        if (block.children) {
          const hit = this.find(id, block.children, block);
          if (hit) return hit;
        }
      }
      return null;
    },
    make(type) {
      const def = this.blockTypes[type];
      const block = { id: G.uid(), type, props: G.clone(def.defaults) };
      if (def.container) block.children = [];
      if (type === 'columns') {
        block.children = [1, 2].map(() => ({ id: G.uid(), type: 'richtext', props: G.clone(this.blockTypes.richtext.defaults) }));
      }
      return block;
    },
    openPicker(parentId) {
      this.pickerParent = parentId;
      this.pickerQuery = '';
      this.$refs.picker.showModal();
      this.$nextTick(() => this.$refs.pickerSearch.focus());
    },
    addBlock(type) {
      const block = this.make(type);
      const parentHit = this.pickerParent ? this.find(this.pickerParent) : null;
      const current = this.find(this.selectedId);
      if (parentHit) parentHit.block.children.push(block);
      else if (current && this.typeOf(current.block).container && current.block.children) current.block.children.push(block);
      else if (current) current.list.splice(current.index + 1, 0, block);
      else this.page.blocks.push(block);
      this.$refs.picker.close();
      this.structureChanged();
      this.select(block.id);
    },
    remove(id) {
      const hit = this.find(id);
      if (!hit) return;
      hit.list.splice(hit.index, 1);
      if (this.selectedId === id || !this.find(this.selectedId)) this.selectedId = null;
      this.structureChanged();
    },
    duplicate(id) {
      const hit = this.find(id);
      if (!hit) return;
      const copy = G.clone(hit.block);
      const renew = (b) => { b.id = G.uid(); (b.children || []).forEach(renew); };
      renew(copy);
      hit.list.splice(hit.index + 1, 0, copy);
      this.structureChanged();
      this.select(copy.id);
    },
    toggleHidden(id) {
      const hit = this.find(id);
      if (!hit) return;
      if (hit.block.hidden) delete hit.block.hidden; else hit.block.hidden = true;
      this.structureChanged();
    },
    move(id, step) {
      const hit = this.find(id);
      if (!hit) return;
      const target = hit.index + step;
      if (target < 0 || target >= hit.list.length) return;
      hit.list.splice(target, 0, hit.list.splice(hit.index, 1)[0]);
      this.structureChanged();
    },
    async convertToHtml(id) {
      const hit = this.find(id);
      if (!hit) return;
      if (!(await G.confirm('The block is replaced by an HTML block containing its generated markup. Its settings panel will no longer apply.',
        { title: 'Convert to HTML?', confirmLabel: 'Convert', danger: false }))) return;
      try {
        const data = await G.api(this.urls.block, { body: { page_id: this.page.id, block: G.clone(hit.block), row_id: this.rowId } });
        const html = { id: G.uid(), type: 'html', props: { ...G.clone(this.blockTypes.html.defaults), html: data.html } };
        hit.list.splice(hit.index, 1, html);
        this.structureChanged();
        this.select(html.id);
      } catch (error) { G.toast(error.message, 'error'); }
    },
    select(id, fromPreview) {
      if (!this.find(id)) return;
      this.selectedId = id;
      this.tab = 'block';
      this.markSelected();
      this.highlight(!fromPreview);
      if (fromPreview) this.$refs.outline.querySelector('.is-selected')?.scrollIntoView({ block: 'nearest' });
    },
    highlight(scroll) {
      G.preview.post(this.$refs.frame, { type: 'granite:highlight', id: this.page.mode === 'blocks' ? this.selectedId : null, scroll });
    },
    structureChanged() { this.renderOutline(); this.touch(); },

    setProp(key, value) {
      if (!this.selected || !this.canEdit) return;
      this.selected.props[key] = value;
      this.touch();
      if (this.typeOf(this.selected).summary_key === key) this.scheduleOutline();
    },
    listOf(field) { const value = this.val(field); return Array.isArray(value) ? value : []; },
    async addToList(field) {
      const item = await G.pickMedia({ images: true });
      if (item) this.setProp(field.key, [...this.listOf(field), item.filename]);
    },
    removeFromList(field, index) { this.setProp(field.key, this.listOf(field).filter((_, i) => i !== index)); },
    moveInList(field, index, step) {
      const list = [...this.listOf(field)], to = index + step;
      if (to < 0 || to >= list.length) return;
      list.splice(to, 0, list.splice(index, 1)[0]);
      this.setProp(field.key, list);
    },
    async chooseMedia(key, accept) {
      const item = await G.pickMedia({ kind: accept || 'image' });
      if (!item) return;
      this.setProp(key, item.filename);
      if (item.alt && this.selected.type === 'image' && !this.selected.props.alt) this.setProp('alt', item.alt);
    },
    mountRich(el, key) {
      const id = this.selectedId;
      G.rich(el, { value: this.val({ key }), onChange: (html) => { if (this.selectedId === id) this.setProp(key, html); } });
    },
    mountCode(el, key, mode) {
      const id = this.selectedId;
      G.code(el, { mode, value: String(this.val({ key }) || ''), lineNumbers: false, readOnly: !this.canEdit,
        onChange: (value) => { if (this.selectedId === id) this.setProp(key, value); } });
    },

    // ---- outline (rendered by hand: it is recursive and drag-sortable) -------
    summary(block) {
      const key = this.typeOf(block).summary_key;
      const raw = key ? block.props[key] : '';
      return String(raw || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60);
    },
    renderOutline() {
      const root = this.$refs.outline;
      (this._sortables || []).forEach((s) => s.destroy());
      this._sortables = [];
      const build = (blocks, list) => {
        list.innerHTML = '';
        blocks.forEach((block) => {
          const type = this.typeOf(block);
          const li = document.createElement('li');
          li.dataset.id = block.id;
          const row = document.createElement('div');
          row.className = 'o-item' + (block.id === this.selectedId ? ' is-selected' : '') + (block.hidden ? ' is-hidden' : '');
          row.innerHTML = `<span class="grip" title="Drag to move">${G.icon('grip')}</span>${G.icon(type.icon)}
            <span class="o-label"></span><span class="o-summary"></span>
            <span class="o-actions">
              ${type.container ? `<button data-act="add" title="Add a block inside">${G.icon('plus')}</button>` : ''}
              <button data-act="up" title="Move up">${G.icon('arrow-up')}</button>
              <button data-act="down" title="Move down">${G.icon('arrow-down')}</button>
              <button data-act="hide" title="${block.hidden ? 'Show on page' : 'Hide from page'}">${G.icon(block.hidden ? 'eye-off' : 'eye')}</button>
              <button data-act="copy" title="Duplicate">${G.icon('copy')}</button>
              <button data-act="del" title="Delete">${G.icon('trash')}</button>
            </span>`;
          row.querySelector('.o-label').textContent = type.label;
          row.querySelector('.o-summary').textContent = this.summary(block);
          if (!this.canEdit) row.querySelector('.o-actions').remove();
          row.addEventListener('click', (event) => {
            const act = event.target.closest('button[data-act]');
            if (!act) return this.select(block.id);
            event.stopPropagation();
            const name = act.dataset.act;
            if (name === 'add') this.openPicker(block.id);
            else if (name === 'up') this.move(block.id, -1);
            else if (name === 'down') this.move(block.id, 1);
            else if (name === 'hide') this.toggleHidden(block.id);
            else if (name === 'copy') this.duplicate(block.id);
            else if (name === 'del') this.remove(block.id);
          });
          li.appendChild(row);
          if (type.container || block.children) {
            const sub = document.createElement('ul');
            sub.className = 'outline';
            build(block.children || [], sub);
            li.appendChild(sub);
          }
          list.appendChild(li);
        });
        if (this.canEdit) {
          this._sortables.push(new Sortable(list, {
            group: 'blocks', handle: '.grip', animation: 130, fallbackOnBody: true, swapThreshold: 0.6,
            emptyInsertThreshold: 12, onEnd: () => this.syncFromOutline(),
          }));
        }
      };
      build(this.page.blocks, root);
    },
    markSelected() {
      this.$refs.outline.querySelectorAll('.o-item').forEach((row) =>
        row.classList.toggle('is-selected', row.parentElement.dataset.id === this.selectedId));
    },
    syncFromOutline() {
      // Rebuild the block tree from the DOM order after a drag.
      const byId = {};
      const index = (list) => list.forEach((b) => { byId[b.id] = b; index(b.children || []); });
      index(this.page.blocks);
      const read = (list) => [...list.children].filter((li) => li.dataset.id).map((li) => {
        const block = byId[li.dataset.id];
        const sub = li.querySelector(':scope > ul.outline');
        if (sub) block.children = read(sub);
        return block;
      });
      this.page.blocks = read(this.$refs.outline);
      this.structureChanged();
    },

    // ---- page settings ------------------------------------------------------
    setMode(mode) {
      if (this.page.mode === mode || !this.canEdit) return;
      this.page.mode = mode;
      this.tab = mode === 'blocks' && this.selected ? 'block' : 'page';
      this.$nextTick(() => { this.sourceEditor.refresh(); this.renderOutline(); });
      this.touch();
    },
    onTableChange() {
      const table = this.collectionTable;
      if (table) {
        if (!table.columns.some((c) => c.key === this.page.slug_column)) this.page.slug_column = table.columns[0]?.key || '';
        this.rowId = table.rows.length ? table.rows[0].id : null;
      } else {
        this.rowId = null;
      }
      this.touch();
    },

    // ---- preview / persistence ----------------------------------------------
    payload() {
      const p = this.page;
      return { title: p.title, slug: p.slug, parent_id: p.parent_id || null, layout_id: p.layout_id || null,
        mode: p.mode, blocks: G.clone(p.blocks), source: p.source, css: p.css, meta: G.clone(p.meta),
        show_in_nav: p.show_in_nav, nav_label: p.nav_label, table_id: p.table_id || null, slug_column: p.slug_column };
    },
    touch() {
      if (!this.canEdit) return;
      this.dirty = true;
      this.saveError = '';
      this.schedulePreview();
      this.scheduleAutosave();
    },
    async refreshPreview() {
      const ticket = (this._ticket = (this._ticket || 0) + 1);
      this.rendering = true;
      try {
        const data = await G.api(this.urls.render, { body: { page_id: this.page.id, page: this.payload(), row_id: this.rowId } });
        if (ticket !== this._ticket) return;
        const frame = this.$refs.frame;
        frame.srcdoc = data.html;
        this.errors = data.errors || [];
      } catch (error) {
        if (ticket === this._ticket) this.errors = [{ where: 'Preview', message: error.message }];
      }
      if (ticket === this._ticket) this.rendering = false;
    },
    async save(opts = {}) {
      if (!this.canEdit || this.saving) return false;
      this.scheduleAutosave.cancel();
      this.saving = true;
      const snapshot = JSON.stringify(this.payload());
      try {
        const data = await G.api(this.urls.save, { body: { ...this.payload(), autosave: !!opts.autosave } });
        this.status = data.status;
        const moved = this.path !== data.path;
        this.path = data.path;
        this.page.slug = data.slug;
        // Only clear the flag if nothing changed while the request was in flight.
        this.dirty = JSON.stringify(this.payload()) !== snapshot;
        this.savedAt = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        this.saveError = '';
        if (!opts.autosave && !opts.quiet) G.toast(moved ? 'Saved. The page address is now ' + data.path : 'Draft saved.', 'success', 2200);
        this.saving = false;
        if (this.dirty) this.scheduleAutosave();
        return true;
      } catch (error) {
        this.saveError = error.message;
        if (!opts.autosave) G.toast(error.message, 'error');
        this.saving = false;
        return false;
      }
    },
    async publish() {
      if (!(await this.save({ quiet: true }))) return;
      try {
        const data = await G.api(this.urls.publish, { body: {} });
        this.status = data.status;
        if (data.export) this.reportExport('Published.', data.export);
        else G.toast('Published. It will be included in the next export.', 'success');
        if (this.tab === 'history') this.loadHistory();
      } catch (error) { G.toast(error.message, 'error'); }
    },
    async unpublish() {
      try {
        const data = await G.api(this.urls.unpublish, { body: {} });
        this.status = data.status;
        if (data.export) this.reportExport('Unpublished.', data.export);
        else G.toast('Unpublished. The page is a draft and is left out of exports.', 'success');
      } catch (error) { G.toast(error.message, 'error'); }
    },
    // Publishing starts an export when that setting is on: say so, then report how it ended.
    async reportExport(prefix, info) {
      if (info.problem) { G.toast(prefix + ' The site was not exported: ' + info.problem, 'warning', 12000); return; }
      G.toast(prefix + ' Exporting the site to ' + info.folder + '…', 'success', 3000);
      for (let i = 0; i < 300; i++) {
        await new Promise((resolve) => setTimeout(resolve, i < 10 ? 700 : 2000));
        let job;
        try {
          const res = await fetch('/export/' + info.job_id + '/status.json', { headers: { Accept: 'application/json' } });
          if (!res.ok) throw new Error();
          job = await res.json();
        } catch (error) { continue; }
        if (!job.finished) continue;
        if (job.status === 'done') {
          G.toast('Site exported to ' + job.folder + ' (' + job.files + ' files' +
            (job.warnings ? ', ' + job.warnings + (job.warnings === 1 ? ' warning' : ' warnings') + ' — see Static export' : '') + ').',
            job.warnings ? 'warning' : 'success');
        } else {
          G.toast('The export failed' + (job.error ? ': ' + job.error : '.') + ' The page is published, but the exported site was not updated. See Static export for the log.', 'error', 15000);
        }
        return;
      }
      G.toast('The export is still running. Check Static export for its result.', 'warning');
    },
    async loadHistory() {
      try {
        const res = await fetch(this.urls.history, { headers: { Accept: 'application/json' } });
        this.history = (await res.json()).revisions;
      } catch (error) { G.toast('Could not load the history.', 'error'); }
    },
    async restore(id) {
      if (!(await G.confirm('The page content is replaced by this version. The current content stays in the history, and nothing is published until you publish.',
        { title: 'Restore this version?', confirmLabel: 'Restore', danger: false }))) return;
      try {
        if (this.dirty) await this.save({ quiet: true });
        await G.api(this.urls.restore.replace(/0$/, id), { body: {} });
        this.dirty = false;
        window.location.reload();
      } catch (error) { G.toast(error.message, 'error'); }
    },
    onKey(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault();
        this.save();
      }
    },
  }));
});
