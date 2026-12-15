/* GraniteCMS data grid: inline cell editing, sorting, filtering, schema editing. */
document.addEventListener('alpine:init', () => {
  const G = window.Granite;
  let seq = 0;
  const keyOf = (label) => {
    const key = (label || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
    return !key ? 'column' : (/^\d/.test(key) ? 'f_' + key : key);
  };

  Alpine.data('dataGrid', (state) => ({
    table: state.table, columns: state.columns, rows: state.rows, urls: state.urls,
    columnTypes: state.column_types, canEdit: state.can_edit,
    query: '', sort: { key: null, dir: 'asc' }, page: 1, pageSize: 100, selected: [],
    editing: null, saving: false, gallery: { row: null, column: null, label: '', items: [] },
    rich: { row: null, column: null, label: '', value: '' }, draft: { name: '', slug: '', description: '', columns: [] },
    keyOf,

    init() {
      // Keep direct references: $refs is unavailable inside handlers whose element was just removed.
      this.bodyEl = this.$refs.body;
      this.wrapEl = this.$refs.wrap;
      if (!this.canEdit) return;
      this.sortable = new Sortable(this.$refs.body, {
        handle: '.grip', draggable: 'tr', animation: 120,
        onEnd: (event) => {
          const from = event.oldDraggableIndex, to = event.newDraggableIndex;
          if (from === to) return;
          // Put the DOM back as Alpine rendered it, then reorder the data.
          const trs = [...this.bodyEl.querySelectorAll(':scope > tr')];
          const item = event.item;
          item.remove();
          const rest = trs.filter((tr) => tr !== item);
          this.bodyEl.insertBefore(item, rest[from] || null);
          const offset = (this.page - 1) * this.pageSize;
          const moved = this.rows.splice(offset + from, 1)[0];
          this.rows.splice(offset + to, 0, moved);
          G.api(this.urls.reorder, { body: { ids: this.rows.map((r) => r.id) } })
            .catch((error) => G.toast(error.message, 'error'));
        },
      });
      new Sortable(this.$refs.schemaList, { handle: '.grip', draggable: '.schema-row', animation: 120, onEnd: (event) => {
        const from = event.oldDraggableIndex, to = event.newDraggableIndex;
        if (from === to) return;
        const moved = this.draft.columns.splice(from, 1)[0];
        this.draft.columns.splice(to, 0, moved);
      } });
    },

    // ---- view ---------------------------------------------------------------
    get canReorder() { return this.canEdit && !this.sort.key && !this.query.trim(); },
    get filtered() {
      const q = this.query.trim().toLowerCase();
      let rows = this.rows;
      if (q) rows = rows.filter((row) => this.columns.some((c) => String(row.data[c.key] ?? '').toLowerCase().includes(q)));
      if (this.sort.key) {
        const key = this.sort.key, sign = this.sort.dir === 'asc' ? 1 : -1;
        rows = [...rows].sort((a, b) => {
          const x = a.data[key], y = b.data[key];
          if (x == null || x === '') return 1;
          if (y == null || y === '') return -1;
          if (typeof x === 'number' && typeof y === 'number') return (x - y) * sign;
          return String(x).localeCompare(String(y), undefined, { numeric: true, sensitivity: 'base' }) * sign;
        });
      }
      return rows;
    },
    get pageCount() { return Math.max(1, Math.ceil(this.filtered.length / this.pageSize)); },
    get pageRows() {
      if (this.page > this.pageCount) this.page = this.pageCount;
      return this.filtered.slice((this.page - 1) * this.pageSize, this.page * this.pageSize);
    },
    get allSelected() { return this.pageRows.length > 0 && this.pageRows.every((r) => this.selected.includes(r.id)); },
    toggleAll(on) {
      const ids = this.pageRows.map((r) => r.id);
      this.selected = on ? [...new Set([...this.selected, ...ids])] : this.selected.filter((id) => !ids.includes(id));
    },
    typeLabel(type) { return (this.columnTypes.find((t) => t.value === type) || {}).label || type; },
    display(value) { return value == null ? '' : String(value); },
    sortBy(key) {
      if (this.sort.key !== key) this.sort = { key, dir: 'asc' };
      else if (this.sort.dir === 'asc') this.sort.dir = 'desc';
      else this.sort = { key: null, dir: 'asc' };
    },

    // ---- cell editing -------------------------------------------------------
    isEditing(row, column) { return !!this.editing && this.editing.rowId === row.id && this.editing.key === column.key; },
    startEdit(row, column, initial) {
      if (!this.canEdit || column.type === 'boolean') return;
      if (column.type === 'gallery') return this.openGallery(row, column);
      if (column.type === 'richtext') return this.openRich(row, column);
      if (column.type === 'media' && initial === undefined) return this.pickMedia(row, column);
      const current = row.data[column.key];
      this.editing = { rowId: row.id, key: column.key, value: initial !== undefined ? initial : (current == null ? '' : String(current)) };
    },
    cancel() { const e = this.editing; this.editing = null; if (e) this.focusCellOf(e.rowId, e.key); },
    async finish(r, c, dr, dc) {
      const edit = this.editing;
      if (!edit) return;
      this.editing = null;
      const row = this.rows.find((x) => x.id === edit.rowId);
      const column = this.columns.find((x) => x.key === edit.key);
      if (row && column) await this.commit(row, column, edit.value);
      if (r !== undefined) this.focusCell(r + (dr || 0), c + (dc || 0));
    },
    async commit(row, column, value) {
      const before = row.data[column.key];
      if (String(before ?? '') === String(value ?? '') && typeof value !== 'boolean') return;
      try {
        const data = await G.api(this.urls.row.replace(/0$/, row.id), { method: 'PATCH', body: { data: { [column.key]: value } } });
        row.data = data.row.data;
      } catch (error) {
        G.toast(error.message, 'error');
        row.data = { ...row.data, [column.key]: before };
      }
    },
    async pickMedia(row, column) {
      const item = await G.pickMedia({});
      if (item) this.commit(row, column, item.filename);
    },
    excerpt(html) {
      if (!html) return '';
      const doc = new DOMParser().parseFromString(String(html).replace(/<\/(p|h[1-6]|li|blockquote|pre)>/g, '$& '), 'text/html');
      const images = doc.querySelectorAll('img').length;
      const text = doc.body.textContent.replace(/\s+/g, ' ').trim();
      return (text.length > 110 ? text.slice(0, 110) + '…' : text) + (images ? ` [${images} image${images === 1 ? '' : 's'}]` : '');
    },
    openRich(row, column) {
      this.rich = { row, column, label: column.label, value: row.data[column.key] || '' };
      const host = this.$refs.richHost;
      host.replaceChildren();
      this.$refs.rich.showModal();
      const quill = G.rich(host, { value: this.rich.value, onChange: (html) => { this.rich.value = html; } });
      quill.focus();
    },
    richSave() {
      const { row, column, value } = this.rich;
      this.$refs.rich.close();
      if (row) this.commit(row, column, value);
    },
    galleryOf(row, column) { const value = row.data[column.key]; return Array.isArray(value) ? value : []; },
    openGallery(row, column) {
      this.gallery = { row, column, label: column.label, items: [...this.galleryOf(row, column)] };
      this.$refs.gallery.showModal();
    },
    async galleryAdd() {
      const item = await G.pickMedia({ images: true });
      if (item) this.gallery.items.push(item.filename);
    },
    async gallerySave() {
      const { row, column, items } = this.gallery;
      this.$refs.gallery.close();
      if (!row) return;
      const before = row.data[column.key];
      try {
        const data = await G.api(this.urls.row.replace(/0$/, row.id), { method: 'PATCH', body: { data: { [column.key]: [...items] } } });
        row.data = data.row.data;
      } catch (error) {
        G.toast(error.message, 'error');
        row.data = { ...row.data, [column.key]: before };
      }
    },
    focusCell(r, c) {
      this.$nextTick(() => {
        const cell = this.bodyEl.querySelector(`td[data-r="${r}"][data-c="${c}"]`);
        if (cell) cell.focus();
      });
    },
    focusCellOf(rowId, key) {
      const r = this.pageRows.findIndex((x) => x.id === rowId);
      const c = this.columns.findIndex((x) => x.key === key);
      if (r >= 0 && c >= 0) this.focusCell(r, c);
    },
    cellKey(event, row, column, r, c) {
      if (this.isEditing(row, column)) return;
      const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
      if (moves[event.key]) {
        event.preventDefault();
        this.focusCell(r + moves[event.key][0], c + moves[event.key][1]);
      } else if (event.key === 'Enter' || event.key === 'F2') {
        event.preventDefault();
        this.startEdit(row, column);
      } else if ((event.key === 'Delete' || event.key === 'Backspace') && this.canEdit && column.type !== 'boolean') {
        event.preventDefault();
        this.commit(row, column, '');
      } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey
                 && !['boolean', 'media', 'gallery', 'richtext', 'select', 'date'].includes(column.type)) {
        event.preventDefault();
        this.startEdit(row, column, event.key);
      }
    },

    // ---- rows ---------------------------------------------------------------
    async addRow() {
      try {
        const data = await G.api(this.urls.rows, { body: { data: {} } });
        this.rows.push(data.row);
        this.query = '';
        this.sort = { key: null, dir: 'asc' };
        this.page = Math.ceil(this.rows.length / this.pageSize);
        this.$nextTick(() => {
          this.wrapEl.scrollTop = this.wrapEl.scrollHeight;
          if (this.columns.length && !['boolean', 'media', 'gallery', 'richtext'].includes(this.columns[0].type)) {
            this.startEdit(data.row, this.columns[0]);
          }
        });
      } catch (error) { G.toast(error.message, 'error'); }
    },
    async deleteSelected() {
      const count = this.selected.length;
      if (!(await G.confirm(`Delete ${count} row${count === 1 ? '' : 's'}? This cannot be undone.`, { confirmLabel: 'Delete' }))) return;
      try {
        await G.api(this.urls.delete_rows, { body: { ids: this.selected } });
        this.rows = this.rows.filter((r) => !this.selected.includes(r.id));
        this.selected = [];
        G.toast(`${count} row${count === 1 ? '' : 's'} deleted.`, 'success', 2200);
      } catch (error) { G.toast(error.message, 'error'); }
    },

    // ---- schema -------------------------------------------------------------
    openSchema() {
      this.draft = { name: this.table.name, slug: this.table.slug, description: this.table.description,
        columns: this.columns.map((c) => ({ ...c, _id: ++seq, _new: false, _keyed: true, _options: (c.options || []).join(', ') })) };
      this.$refs.schema.showModal();
    },
    addColumn() {
      this.draft.columns.push({ _id: ++seq, _new: true, _keyed: false, _options: '', key: '', label: '', type: 'text', required: false });
      this.$nextTick(() => {
        const inputs = this.$refs.schemaList.querySelectorAll('.schema-row:last-child input');
        if (inputs.length) inputs[0].focus();
      });
    },
    async saveSchema() {
      const kept = new Set(this.draft.columns.filter((c) => !c._new).map((c) => c.key));
      const removed = this.columns.filter((c) => !kept.has(c.key));
      if (removed.length && this.rows.length) {
        const names = removed.map((c) => c.label).join(', ');
        if (!(await G.confirm(`Removing ${removed.length === 1 ? 'the column' : 'the columns'} ${names} deletes that data from all ${this.rows.length} row(s). This cannot be undone.`,
          { title: 'Remove column data?', confirmLabel: 'Remove and save' }))) return;
      }
      this.saving = true;
      try {
        const data = await G.api(this.urls.schema, { body: {
          name: this.draft.name, slug: this.draft.slug, description: this.draft.description,
          columns: this.draft.columns.map((c) => ({ key: c.key || c.label, label: c.label, type: c.type, required: c.required, options: c._options })) } });
        this.columns = data.columns;
        this.rows = data.rows;
        this.table = data.table;
        if (this.sort.key && !this.columns.some((c) => c.key === this.sort.key)) this.sort = { key: null, dir: 'asc' };
        this.$refs.schema.close();
        G.toast(data.cleared ? `Saved. ${data.cleared} value(s) did not fit their new column type and were cleared.` : 'Table saved.',
          data.cleared ? 'warning' : 'success');
      } catch (error) { G.toast(error.message, 'error'); }
      this.saving = false;
    },
  }));
});
