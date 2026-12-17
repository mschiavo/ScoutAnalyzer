/* Apply Tabler primitives while preserving ScoutAnalyzer's existing handlers. */
(() => {
  const iconRoot = '/static/vendor/tabler/icons/';
  const buttonIcons = {
    'btn-login': 'lock', 'btn-logout': 'logout', 'btn-open-audit-modal': 'file-upload',
    'btn-open-matches-modal': 'list', 'btn-open-calendar-upload': 'calendar',
    'btn-open-rosters': 'users', 'btn-open-anomalies-page': 'adjustments',
    'btn-open-timecode-alignment': 'tools', 'btn-quick-delete-match': 'trash',
    'stats-edit': 'settings', 'zone-edit': 'settings', 'stats-save': 'check',
    'btn-calendar-sync': 'refresh', 'btn-export-anomalies-md': 'file-upload'
  };
  const navIcons = ['ball-volleyball', 'chart-bar', 'users', 'shield', 'tools'];
  const emojiIcons = [
    [/^🏐/u, 'ball-volleyball'], [/^👥/u, 'users'], [/^🔙/u, 'arrow-left'],
    [/^⚠️?/u, 'alert-triangle'], [/^🔄/u, 'refresh'], [/^🗑️?/u, 'trash'],
    [/^📁/u, 'folder'], [/^✏️?/u, 'edit'], [/^👁️?/u, 'eye'],
    [/^📅/u, 'calendar'], [/^📥/u, 'download'], [/^📤/u, 'upload'],
    [/^✅/u, 'check'], [/^⏱️?/u, 'clock'], [/^🛠️?/u, 'tools'],
    [/^📋/u, 'clipboard'], [/^🔍/u, 'search'], [/^⚡/u, 'adjustments']
  ];

  function icon(name, className) {
    const image = document.createElement('img');
    image.src = `${iconRoot}${name}.svg`;
    image.className = className;
    image.alt = '';
    image.setAttribute('aria-hidden', 'true');
    return image;
  }

  function enhance(root) {
    const nodes = selector => [
      ...(root.nodeType === 1 && root.matches(selector) ? [root] : []),
      ...(root.querySelectorAll ? root.querySelectorAll(selector) : [])
    ];
    nodes('select').forEach(control => control.classList.add('form-select', 'form-select-sm'));
    nodes('input[type="text"],input[type="password"],input[type="email"],input[type="number"],input[type="date"],input[type="time"],textarea')
      .forEach(control => control.classList.add('form-control', 'form-control-sm'));
    nodes('input[type="checkbox"],input[type="radio"]').forEach(control => {
      if (!control.closest('.zone-segment')) control.classList.add('form-check-input');
    });
    nodes('table').forEach(table => table.classList.add('table', 'table-vcenter'));
    nodes('button:not(.btn):not(.side-heading):not(.side-toggle):not(.tab):not(.btn-close)')
      .forEach(button => button.classList.add('btn', 'btn-outline-secondary', 'btn-sm'));
    nodes('.admin-view-title-block h2, .modal-header h2, .modal-header h3, button.btn').forEach(element => {
      if (element.querySelector(':scope > .ui-icon')) return;
      const firstText = [...element.childNodes].find(node => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
      if (!firstText) return;
      const original = firstText.textContent;
      const match = emojiIcons.find(([pattern]) => pattern.test(original.trimStart()));
      if (!match) return;
      firstText.textContent = original.replace(/^\s*/, '').replace(match[0], '').trimStart();
      element.prepend(icon(match[1], 'ui-icon'));
    });
    nodes('button[id]').forEach(button => {
      const name = buttonIcons[button.id];
      if (name && !button.querySelector(':scope > .ui-icon')) {
        if (button.classList.contains('btn-icon-only')) {
          for (const node of button.childNodes) if (node.nodeType === Node.TEXT_NODE) node.textContent = '';
        }
        button.prepend(icon(name, 'ui-icon'));
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.documentElement.setAttribute('data-bs-theme', 'light');
    document.querySelectorAll('.side-group > .side-heading').forEach((heading, index) => {
      heading.prepend(icon(navIcons[index], 'nav-icon'));
    });
    const sideToggle = document.getElementById('side-toggle');
    sideToggle.prepend(icon('menu-2', 'nav-icon'));
    for (const node of sideToggle.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) { node.textContent = ' '; break; }
    }
    for (const selector of ['.brand .logo', '.login-logo']) {
      const holder = document.querySelector(selector);
      if (holder) holder.replaceChildren(icon('ball-volleyball', 'brand-icon'));
    }
    enhance(document);
    const observer = new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node.nodeType === 1) enhance(node);
        else if (node.nodeType === Node.TEXT_NODE && node.parentElement?.matches('button')) enhance(node.parentElement);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });
})();
