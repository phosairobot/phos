document.addEventListener('DOMContentLoaded', () => {
  const rows = [...document.querySelectorAll('[data-location-row]')];
  const setEditing = (row, editing) => {
    row.querySelector('[data-location-display]').hidden = editing;
    row.querySelector('[data-location-rename]').hidden = !editing;
    row.querySelector('[data-location-view-actions]').hidden = editing;
    row.querySelector('[data-location-edit-actions]').hidden = !editing;
  };
  rows.forEach(row => {
    const form = row.querySelector('[data-location-rename]');
    const input = form.querySelector('input[name="name"]');
    row.querySelector('[data-location-edit]').addEventListener('click', () => {
      rows.forEach(other => {
        if (other !== row) {
          other.querySelector('[data-location-rename] input[name="name"]').value = other.querySelector('[data-location-display]').textContent.trim();
          setEditing(other, false);
        }
      });
      setEditing(row, true);
      input.focus();
      input.select();
    });
    row.querySelector('[data-location-cancel]').addEventListener('click', () => {
      input.value = row.querySelector('[data-location-display]').textContent.trim();
      setEditing(row, false);
      row.querySelector('[data-location-edit]').focus();
    });
    form.addEventListener('submit', event => {
      if (form.dataset.submitting === 'true') {
        event.preventDefault();
        return;
      }
      form.dataset.submitting = 'true';
      row.querySelector('.physical-context-save').disabled = true;
    });
  });
  document.querySelectorAll('[data-confirm-delete]').forEach(form => {
    form.addEventListener('submit', event => {
      if (!window.confirm(`Delete ${form.dataset.confirmDelete}?`)) event.preventDefault();
    });
  });
  const form = document.querySelector('[data-physical-context-bulk]');
  if (!form) return;
  const boxes = [...form.querySelectorAll('input[name="sources"]')];
  const count = form.querySelector('[data-selected-count]');
  const update = () => { count.textContent = `${boxes.filter(box => box.checked).length} selected`; };
  form.querySelector('[data-select-all]').addEventListener('click', () => { boxes.forEach(box => { box.checked = true; }); update(); });
  form.querySelector('[data-deselect-all]').addEventListener('click', () => { boxes.forEach(box => { box.checked = false; }); update(); });
  boxes.forEach(box => box.addEventListener('change', update));
  update();
});
