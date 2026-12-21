#!/usr/bin/env python3
"""Patch upstream app.js with mobile-friendly library management.

Shared by the iOS Rust patch (`prepare_ios_rust.py`) and the Android app.js
transpiler (`build_android_appjs.py`). The added UI uses the native delete
bridge exposed by each wrapper app (`window.TnmNative` on Android and
`window.webkit.messageHandlers.tnmDelete` on iOS), so the same frontend code
works with the prebuilt Android kernel binary as well as the iOS build.
"""

from __future__ import annotations

NEW_LIBRARY_HELPERS = r"""
// ── Mobile library helpers ─────────────────────────────────────────

let libraryRootPath = '';

function tnmIsIosClient() {
  return document.documentElement.classList.contains('tnm-ios');
}

function tnmNativeDelete(root, rel) {
  return new Promise((resolve) => {
    try {
      if (window.TnmNative && typeof window.TnmNative.deleteLibraryItem === 'function') {
        const raw = window.TnmNative.deleteLibraryItem(root || '', rel || '');
        let data = null;
        try { data = JSON.parse(raw); } catch (e) { data = null; }
        resolve(data || { ok: false, error: '删除失败：原生返回异常' });
        return;
      }
      if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.tnmDelete) {
        if (!window.__tnmDeleteResolvers) window.__tnmDeleteResolvers = {};
        const id = 'd' + Date.now() + '_' + Math.floor(Math.random() * 1000000);
        window.__tnmDeleteResolvers[id] = resolve;
        window.webkit.messageHandlers.tnmDelete.postMessage({ id: id, root: root || '', rel: rel || '' });
        setTimeout(() => {
          if (window.__tnmDeleteResolvers && window.__tnmDeleteResolvers[id]) {
            delete window.__tnmDeleteResolvers[id];
            resolve({ ok: false, error: '删除超时，请重试' });
          }
        }, 15000);
        return;
      }
      resolve({ ok: false, error: '当前环境不支持删除，请在手机 App 内操作' });
    } catch (err) {
      resolve({ ok: false, error: (err && err.message) ? err.message : '删除失败' });
    }
  });
}

window.__tnmNativeDeleteResult = function (id, ok, message) {
  const resolvers = window.__tnmDeleteResolvers || {};
  const fn = resolvers[id];
  if (!fn) return;
  delete resolvers[id];
  fn({ ok: !!ok, error: message || '' });
};

function tnmLibraryMeta(it) {
  const kind = (it && it.kind) || 'file';
  const name = (it && it.name) || '';
  if (kind === 'dir') {
    return { label: '', tip: '', tone: '', duplicate: false, dir: true };
  }
  const dupMatch = name.match(/^(.*?)\s+\((\d+)\)(\.[^.\/]+)$/);
  if (dupMatch) {
    return { label: '重复副本', tip: '', tone: 'warn', duplicate: true };
  }
  return { label: '', tip: '', tone: '', duplicate: false };
}

function ensureTnmLibraryGuide() {
  const section = document.getElementById('library');
  if (!section) return null;
  let guide = document.getElementById('tnmLibraryGuide');
  if (!guide) {
    guide = document.createElement('div');
    guide.id = 'tnmLibraryGuide';
    guide.className = 'card tnm-lib-guide';
    const heading = section.querySelector('h2');
    if (heading && heading.parentNode === section) {
      section.insertBefore(guide, heading.nextSibling);
    } else {
      section.insertBefore(guide, section.firstChild);
    }
  }
  return guide;
}

function enhanceTnmConfigUi() {
  const select = document.getElementById('cfgNovelFormat');
  if (!select) return;
  const labels = {
    epub: 'EPUB',
    txt: 'TXT',
    pdf: 'PDF',
    bulk_txt: '散装 TXT',
    ask_after_download: '下载后选择'
  };
  const order = ['epub', 'txt', 'pdf', 'ask_after_download', 'bulk_txt'];
  const options = Array.prototype.slice.call(select.options);
  options.forEach((opt) => {
    if (labels[opt.value]) opt.textContent = labels[opt.value];
  });
  order.forEach((value) => {
    const found = Array.prototype.slice.call(select.options).find((opt) => opt.value === value);
    if (found) select.appendChild(found);
  });
  const field = select.parentNode;
  if (field && !field.querySelector('.tnm-config-note')) {
    const note = document.createElement('div');
    note.className = 'tnm-config-note';
    note.textContent = '切换格式重新下载后，旧文件会归档到 olds。';
    field.appendChild(note);
  }
}
"""

NEW_REFRESH_LIBRARY = r"""async function refreshLibrary(start = true) {
  if (start && libraryPollTimer) {
    clearTimeout(libraryPollTimer);
    libraryPollTimer = null;
  }

  const params = new URLSearchParams();
  if (libraryPath) params.set('path', libraryPath);
  params.set('start', start ? 'true' : 'false');
  const qs = params.toString() ? `?${params.toString()}` : '';
  const data = await j(`/api/library${qs}`);
  const items = data.items || [];
  libraryPath = (data.path || '').toString();
  if (data.root) libraryRootPath = data.root.toString();
  const running = !!data.running;
  const scanned = Number(data.scanned || items.length || 0);

  const pathLabel = document.getElementById('libPath');
  const backBtn = document.getElementById('libBack');
  const hint = document.getElementById('libHint');
  if (pathLabel) pathLabel.textContent = libraryPath ? `/${libraryPath}` : '/';
  if (backBtn) backBtn.disabled = !libraryPath;
  if (hint) {
    if (data.error) {
      hint.textContent = `读取失败：${data.error}`;
    } else if (running) {
      hint.textContent = `分批读取中，已发现 ${items.length} 项 / 已检查 ${scanned} 项`;
    } else {
      hint.textContent = `共 ${items.length} 项`;
    }
  }

  const duplicateCount = items.filter((it) => tnmLibraryMeta(it).duplicate).length;
  const guide = ensureTnmLibraryGuide();
  if (guide) {
    guide.innerHTML = `
      <div class="tnm-lib-guide-title">下载库管理</div>
      <div class="tnm-lib-guide-text">每个文件右侧都有<b>删除</b>按钮；带“(1)”等编号的是重复下载副本，可一键清理。</div>
      <div class="tnm-lib-guide-actions">
        <button type="button" class="sm" id="tnmLibRefresh">刷新列表</button>
        ${duplicateCount > 0 ? `<button type="button" class="sm tnm-danger-btn" id="tnmLibCleanDup">清理重复副本（${duplicateCount}）</button>` : ''}
      </div>
    `;
    const refreshBtn = document.getElementById('tnmLibRefresh');
    if (refreshBtn) {
      refreshBtn.addEventListener('click', () => {
        refreshLibrary(true).catch((err) => alert(err));
      });
    }
    const cleanBtn = document.getElementById('tnmLibCleanDup');
    if (cleanBtn) {
      cleanBtn.addEventListener('click', async () => {
        const duplicates = items.filter((it) => tnmLibraryMeta(it).duplicate);
        if (duplicates.length === 0) return;
        if (!confirm(`发现 ${duplicates.length} 个重复副本（文件名带“(1)”等编号）。\n是否删除这些副本？无编号的原文件会保留。`)) return;
        cleanBtn.disabled = true;
        cleanBtn.textContent = '清理中…';
        let removed = 0;
        const errors = [];
        for (const item of duplicates) {
          const rel = item.rel_path || item.name || '';
          const res = await tnmNativeDelete(libraryRootPath, rel);
          if (res && res.ok) {
            removed += 1;
          } else {
            errors.push(`${item.name || rel}：${(res && res.error) || '删除失败'}`);
          }
        }
        await refreshLibrary(true).catch(() => {});
        if (errors.length > 0) {
          alert(`已删除 ${removed} 个，${errors.length} 个失败：\n${errors.slice(0, 3).join('\n')}`);
        }
      });
    }
  }

  const tbody = document.getElementById('libraryBody');
  if (!tbody) return;
  if (!tbody.dataset.tnmDeleteBound) {
    tbody.dataset.tnmDeleteBound = '1';
    tbody.addEventListener('click', async (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('.deleteLibItem') : null;
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      const rel = btn.getAttribute('data-path') || '';
      const name = btn.getAttribute('data-name') || rel;
      const isDir = btn.getAttribute('data-kind') === 'dir';
      if (!rel) return;
      const message = isDir
        ? `确定删除文件夹「${name}」及其中的所有文件吗？\n删除后无法恢复。`
        : `确定删除「${name}」吗？\n删除后无法恢复。`;
      if (!confirm(message)) return;
      const oldText = btn.textContent;
      btn.disabled = true;
      btn.textContent = '删除中…';
      const res = await tnmNativeDelete(libraryRootPath, rel);
      if (!res || !res.ok) {
        btn.disabled = false;
        btn.textContent = oldText;
        alert(`删除失败：${(res && res.error) || '未知错误'}`);
        return;
      }
      await refreshLibrary(true).catch((err) => alert(err));
    });
  }

  const sortedItems = items.slice().sort((a, b) => {
    const ma = tnmLibraryMeta(a);
    const mb = tnmLibraryMeta(b);
    const rank = (m) => (m.dir ? 2 : (m.duplicate ? 1 : 0));
    const diff = rank(ma) - rank(mb);
    if (diff !== 0) return diff;
    return String(a.name || '').localeCompare(String(b.name || ''));
  });

  tbody.innerHTML = '';
  const actionLabel = tnmIsIosClient() ? '分享/导出' : '保存到手机';
  for (const it of sortedItems) {
    const tr = document.createElement('tr');
    const kind = it.kind || 'file';
    const rel = it.rel_path || '';
    const name = it.name || rel;
    const meta = tnmLibraryMeta(it);
    const displayName = kind === 'dir' && name === 'olds' ? '旧版本归档' : name;
    const encodedRel = encodePathSegments(rel);
    const hrefFile = webUrl(`/download/${encodedRel}`);
    const hrefZip = webUrl(`/download-zip/${encodedRel}`);
    const sizeText = kind === 'dir'
      ? (it.file_count == null ? '文件夹' : `${fmtBytes(it.size)} (${Number(it.file_count || 0)} 文件)`)
      : fmtBytes(it.size);
    const timeText = fmtTime(it.modified_ms);
    const badge = meta.label
      ? `<div class="tnm-lib-badges"><span class="tnm-badge tnm-badge-${meta.tone}">${esc(meta.label)}</span></div>`
      : '';
    const tipHtml = meta.tip ? `<div class="tnm-lib-tip">${esc(meta.tip)}</div>` : '';
    const deleteBtn = `<button type="button" class="sm tnm-danger-btn deleteLibItem" data-path="${esc(rel)}" data-name="${esc(displayName)}" data-kind="${esc(kind)}">删除</button>`;

    if (kind === 'dir') {
      tr.innerHTML = `
        <td><div class="tnm-lib-name">${esc(displayName)}</div>${badge}${tipHtml}</td>
        <td>${esc(sizeText)}</td>
        <td>${esc(timeText)}</td>
        <td class="tnm-lib-actions-cell"><div class="tnm-lib-actions">
          <button type="button" class="openDir sm primary" data-path="${esc(rel)}">打开</button>
          <a class="tnm-action-btn" href="${hrefZip}">打包下载</a>
          ${deleteBtn}
        </div></td>
      `;
    } else {
      tr.innerHTML = `
        <td><div class="tnm-lib-name">${esc(name)}</div>${badge}${tipHtml}</td>
        <td>${esc(sizeText)}</td>
        <td>${esc(timeText)}</td>
        <td class="tnm-lib-actions-cell"><div class="tnm-lib-actions">
          <a class="tnm-action-btn primary" href="${hrefFile}">${actionLabel}</a>
          ${deleteBtn}
        </div></td>
      `;
    }
    tbody.appendChild(tr);
  }

  if (items.length === 0) {
    if (running) {
      tbody.innerHTML = '<tr class="empty-row"><td colspan="4">正在分批读取下载库，结果会陆续出现…</td></tr>';
    } else {
      tbody.innerHTML = '<tr class="empty-row"><td colspan="4">下载库还是空的，先去首页搜索并下载一本书吧</td></tr>';
    }
  }

  if (running) {
    scheduleLibraryPoll();
  }
}
"""

NEW_FORMAT_MODAL = r"""function showFormatModal(job) {
  pendingFormatJobId = job.id;
  const allOptions = job.format_options || [];
  // 手机端不提供“散装文件”，避免一次生成大量零散章节文件造成混乱。
  pendingFormatOptions = allOptions.filter((opt) => opt.value !== 'bulk_txt');
  if (pendingFormatOptions.length === 0) pendingFormatOptions = allOptions;
  pendingFormatOptions.sort((a, b) => (a.value === 'epub' ? 0 : 1) - (b.value === 'epub' ? 0 : 1));
  const modal = document.getElementById('formatModal');
  const hint = document.getElementById('formatJobHint');
  const options = document.getElementById('formatOptions');
  if (!modal || !options) return;

  if (hint) {
    const title = job.title || job.book_id || '';
    hint.textContent = title
      ? `《${title}》 · 请选择下载格式`
      : '请选择下载格式';
  }

  const infoMap = {
    epub: { title: 'EPUB', desc: '' },
    txt: { title: 'TXT', desc: '' },
    pdf: { title: 'PDF', desc: '' },
    bulk_txt: { title: '散装 TXT', desc: '' }
  };
  const defaultIdx = Math.max(0, pendingFormatOptions.findIndex((opt) => opt.value === 'epub'));
  options.innerHTML = '';
  pendingFormatOptions.forEach((opt, idx) => {
    const id = `formatOpt_${idx}`;
    const info = infoMap[opt.value] || { title: opt.label || opt.value, desc: '' };
    const row = document.createElement('label');
    row.className = 'row tnm-format-option';
    row.innerHTML = `
      <input type="radio" name="formatOpt" id="${id}" value="${esc(opt.value)}" ${idx === defaultIdx ? 'checked' : ''} />
      <span class="tnm-format-pick"><b>${esc(info.title)}</b>${info.desc ? `<span class="small k">${esc(info.desc)}</span>` : ''}</span>
    `;
    options.appendChild(row);
  });
  document.body.style.overflow = 'hidden';
  modal.classList.remove('hidden');
}
"""


def apply_mobile_ux(js: str) -> str:
    """Apply shared mobile library / format-choice UX patches."""
    guide_marker = "// ── Library ────────────────────────────────────────────────────────\n"
    if guide_marker not in js:
        raise RuntimeError("library marker not found in app.js")
    js = js.replace(guide_marker, guide_marker + NEW_LIBRARY_HELPERS + "\n\n", 1)

    start_marker = "async function refreshLibrary(start = true) {"
    end_marker = "\n// ── Search"
    start = js.index(start_marker)
    end = js.index(end_marker, start)
    js = js[:start] + NEW_REFRESH_LIBRARY + js[end:]

    fmt_marker = "function showFormatModal(job) {"
    fmt_end_marker = "\nasync function submitFormatChoice(value) {"
    fstart = js.index(fmt_marker)
    fend = js.index(fmt_end_marker, fstart)
    js = js[:fstart] + NEW_FORMAT_MODAL + js[fend:]

    old_refresh_config = "async function refreshConfig() {\n"
    if old_refresh_config not in js:
        raise RuntimeError("refreshConfig not found in app.js")
    js = js.replace(old_refresh_config, old_refresh_config + "  enhanceTnmConfigUi();\n", 1)

    # Keep full-config format labels plain and short
    js = js.replace("{ value: 'txt', label: 'txt' },", "{ value: 'txt', label: 'TXT' },", 1)
    js = js.replace("{ value: 'epub', label: 'epub' },", "{ value: 'epub', label: 'EPUB' },", 1)
    js = js.replace("{ value: 'pdf', label: 'pdf' },", "{ value: 'pdf', label: 'PDF' },", 1)
    return js
