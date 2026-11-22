/**
 * base.js — Shared UI logic cho tất cả trang
 * - Sidebar mobile toggle (hamburger)
 * - Pagination helper
 * - Filter table helper
 */
(function () {
  'use strict';

  // ── Hamburger / Sidebar Mobile Toggle ──────────────────
  const sidebar   = document.getElementById('sidebar');
  const hamburger = document.getElementById('hamburger-btn');
  const overlay   = document.getElementById('sidebar-overlay');

  function openSidebar() {
    sidebar && sidebar.classList.add('open');
    overlay && overlay.classList.add('active');
    document.body.style.overflow = 'hidden';
  }

  function closeSidebar() {
    sidebar && sidebar.classList.remove('open');
    overlay && overlay.classList.remove('active');
    document.body.style.overflow = '';
  }

  if (hamburger) {
    hamburger.addEventListener('click', function () {
      sidebar && sidebar.classList.contains('open') ? closeSidebar() : openSidebar();
    });
  }

  if (overlay) {
    overlay.addEventListener('click', closeSidebar);
  }

  // Close sidebar when nav-item clicked on mobile
  document.querySelectorAll('.nav-item').forEach(function (item) {
    item.addEventListener('click', function () {
      if (window.innerWidth <= 640) closeSidebar();
    });
  });

  // ── Table Filter (search) ───────────────────────────────
  window.filterTable = function (tableId, query) {
    const table = document.getElementById(tableId);
    if (!table) return;
    const q = query.toLowerCase().trim();
    table.querySelectorAll('tbody tr').forEach(function (row) {
      const text = row.textContent.toLowerCase();
      row.style.display = !q || text.includes(q) ? '' : 'none';
    });
    // Reset pagination after filter
    const wrapper = table.closest('[data-paginate]');
    if (wrapper) paginateTable(wrapper, 1);
  };

  // ── Pagination ──────────────────────────────────────────
  const PAGE_SIZE = 8;

  function paginateTable(wrapper, page) {
    const table    = wrapper.querySelector('table');
    if (!table) return;
    const rows     = Array.from(table.querySelectorAll('tbody tr:not([style*="display: none"])'));
    const total    = rows.length;
    const pages    = Math.max(1, Math.ceil(total / PAGE_SIZE));
    page = Math.min(Math.max(1, page), pages);

    rows.forEach(function (row, i) {
      const inPage = i >= (page - 1) * PAGE_SIZE && i < page * PAGE_SIZE;
      // Only hide if not already hidden by filter
      if (row.style.display !== 'none' || inPage) {
        row.style.display = inPage ? '' : 'none';
      }
    });

    // Re-render pagination controls
    let ctrl = wrapper.querySelector('.pagination-ctrl');
    if (!ctrl) {
      ctrl = document.createElement('div');
      ctrl.className = 'pagination-ctrl';
      wrapper.appendChild(ctrl);
    }

    if (pages <= 1) { ctrl.innerHTML = ''; return; }

    let html = '<div class="pagination">';
    html += '<button class="pg-btn" data-pg="' + (page - 1) + '" ' + (page === 1 ? 'disabled' : '') + '>‹ Trước</button>';

    // Page numbers — show max 5 around current
    const start = Math.max(1, page - 2);
    const end   = Math.min(pages, page + 2);
    if (start > 1)     html += '<button class="pg-btn" data-pg="1">1</button>' + (start > 2 ? '<span class="pg-ellipsis">…</span>' : '');
    for (let p = start; p <= end; p++) {
      html += '<button class="pg-btn' + (p === page ? ' active' : '') + '" data-pg="' + p + '">' + p + '</button>';
    }
    if (end < pages)   html += (end < pages - 1 ? '<span class="pg-ellipsis">…</span>' : '') + '<button class="pg-btn" data-pg="' + pages + '">' + pages + '</button>';

    html += '<button class="pg-btn" data-pg="' + (page + 1) + '" ' + (page === pages ? 'disabled' : '') + '>Tiếp ›</button>';
    html += '<span class="pg-info">Trang ' + page + '/' + pages + ' (' + total + ' mục)</span>';
    html += '</div>';
    ctrl.innerHTML = html;

    ctrl.querySelectorAll('.pg-btn:not([disabled])').forEach(function (btn) {
      btn.addEventListener('click', function () {
        paginateTable(wrapper, parseInt(this.dataset.pg));
      });
    });
  }

  // Init pagination on all [data-paginate] wrappers
  document.querySelectorAll('[data-paginate]').forEach(function (wrapper) {
    paginateTable(wrapper, 1);
  });

})();
