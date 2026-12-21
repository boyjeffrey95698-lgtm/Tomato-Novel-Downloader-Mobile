#!/usr/bin/env python3
"""Patch upstream app.js search interaction to show clear loading/result/error states.

Shared by the iOS build patch (prepare_ios_rust.py) and the Android app.js
transpiler (build_android_appjs.py). The upstream search button gives no visual
feedback while /api/search is in flight, so mobile users cannot tell whether the
tap worked. This patch only touches the Web UI script and keeps using the same
upstream /api/search endpoint.
"""

from __future__ import annotations

import re

NEW_DO_SEARCH = r"""let searchSerial = 0;

function searchControls() {
  const form = document.getElementById('searchForm');
  const btn = form ? form.querySelector('button[type="submit"]') : null;
  return { form, btn };
}

function setSearchLoading(keyword) {
  const out = document.getElementById('searchResults');
  const hint = document.getElementById('searchHint');
  const { form, btn } = searchControls();
  if (out) {
    out.innerHTML = `<tr class="empty-row search-loading-row"><td colspan="4"><span class="tnm-spinner" aria-hidden="true"></span><span>正在搜索“${esc(keyword)}”…</span></td></tr>`;
  }
  if (hint) {
    hint.textContent = '正在搜索，请稍候…';
    hint.classList.add('tnm-searching');
    hint.classList.remove('tnm-search-error');
  }
  if (form) form.setAttribute('aria-busy', 'true');
  if (btn) {
    if (!btn.dataset.originalText) btn.dataset.originalText = btn.textContent;
    btn.disabled = true;
    btn.textContent = '搜索中…';
    btn.classList.add('tnm-searching');
  }
}

function clearSearchLoading() {
  const hint = document.getElementById('searchHint');
  const { form, btn } = searchControls();
  if (form) form.removeAttribute('aria-busy');
  if (btn) {
    btn.disabled = false;
    btn.textContent = btn.dataset.originalText || '搜索/下载';
    btn.classList.remove('tnm-searching');
  }
  if (hint) hint.classList.remove('tnm-searching');
}

function setSearchHint(message, isError) {
  const hint = document.getElementById('searchHint');
  if (!hint) return;
  hint.textContent = message || '';
  hint.classList.toggle('tnm-search-error', !!isError);
}

async function doSearch(q) {
  const out = document.getElementById('searchResults');
  const keyword = (q || '').trim();
  if (!out) return;
  if (!keyword) {
    ++searchSerial;
    out.innerHTML = '<tr class="empty-row search-empty-row"><td colspan="4">请输入书名或作者关键词开始搜索</td></tr>';
    setSearchHint('请输入书名、作者或 Book ID', false);
    const input = document.getElementById('q');
    if (input) input.focus();
    return;
  }

  const serial = ++searchSerial;
  const startedAt = Date.now();
  setSearchLoading(keyword);
  try {
    const minDelay = new Promise(resolve => setTimeout(resolve, 350));
    const [data] = await Promise.all([
      j(`/api/search?q=${encodeURIComponent(keyword)}`),
      minDelay,
    ]);
    if (serial !== searchSerial) return;

    const items = (data && data.items) || [];
    const seconds = ((Date.now() - startedAt) / 1000).toFixed(1);
    if (items.length === 0) {
      out.innerHTML = `<tr class="empty-row search-empty-row"><td colspan="4">没有找到“${esc(keyword)}”相关书籍<br><span class="small">换个书名、作者名或更短的关键词试试</span></td></tr>`;
      setSearchHint(`未找到相关书籍 · 用时 ${seconds}s`, false);
      return;
    }

    out.innerHTML = '';
    items.forEach((b) => {
      const raw = b.raw || {};
      const abstract = (b.abstract || raw.abstract || raw.book_abstract || '').toString().trim();
      const score = (b.score || raw.score || '').toString().trim();
      const status = (b.status || raw.status || '').toString().trim();
      const meta = [score ? `评分 ${score}` : '', status].filter(Boolean).join(' · ');
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td>
          <div class="tnm-search-title">${esc(b.title ?? b.book_name ?? '')}</div>
          ${meta ? `<div class="small k tnm-search-meta">${esc(meta)}</div>` : ''}
          ${abstract ? `<div class="small k tnm-search-abstract">${esc(abstract.length > 60 ? abstract.slice(0, 60) + '…' : abstract)}</div>` : ''}
        </td>
        <td>${esc(b.author ?? '')}</td>
        <td><code>${esc(b.book_id)}</code></td>
        <td><button data-bookid="${esc(b.book_id)}" class="startDownload sm primary">下载</button></td>
      `;
      out.appendChild(tr);
    });
    setSearchHint(`找到 ${items.length} 部相关作品 · 用时 ${seconds}s`, false);
  } catch (err) {
    if (serial !== searchSerial) return;
    let message = (err && err.message) ? err.message : String(err || '未知错误');
    if (message.length > 140) message = message.slice(0, 140) + '…';
    out.innerHTML = `<tr class="empty-row search-error-row"><td colspan="4">搜索失败：${esc(message)}<br><span class="small">请检查网络后重试</span></td></tr>`;
    setSearchHint('搜索失败，请检查网络后重试', true);
  } finally {
    if (serial === searchSerial) clearSearchLoading();
  }
}
"""

NEW_SEARCH_FORM = r"""  // -- Search --
  const searchForm = document.getElementById('searchForm');
  if (searchForm) {
    searchForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const input = document.getElementById('q');
      const q = input ? input.value.trim() : '';
      const bookId = parseBookId(q);
      if (bookId) {
        const btn = searchForm.querySelector('button[type="submit"]');
        const original = btn ? btn.textContent : '';
        if (btn) {
          btn.disabled = true;
          btn.textContent = '处理中…';
          btn.classList.add('tnm-searching');
        }
        setSearchHint(`正在创建下载任务：${bookId}…`, false);
        try {
          await startDownload(bookId);
          setSearchHint(`已创建下载任务：${bookId}`, false);
          const out = document.getElementById('searchResults');
          if (out) out.innerHTML = '<tr class="empty-row"><td colspan="4">已加入任务队列，可在“任务”页查看进度</td></tr>';
        } catch (err) {
          let message = (err && err.message) ? err.message : String(err || '创建任务失败');
          if (message.length > 140) message = message.slice(0, 140) + '…';
          setSearchHint('创建任务失败，请重试', true);
          const out = document.getElementById('searchResults');
          if (out) out.innerHTML = `<tr class="empty-row search-error-row"><td colspan="4">创建任务失败：${esc(message)}</td></tr>`;
        } finally {
          if (btn) {
            btn.disabled = false;
            btn.textContent = original || '搜索/下载';
            btn.classList.remove('tnm-searching');
          }
        }
        return;
      }
      await doSearch(q);
    });
  }
"""


def apply_search_ux(js: str) -> str:
    """Replace upstream doSearch() and the search form handler with clearer UX."""
    start_marker = "async function doSearch(q) {"
    end_marker = "\n// ── Preview"
    start = js.index(start_marker)
    end = js.index(end_marker, start)
    js = js[:start] + NEW_DO_SEARCH + js[end:]

    form_marker = "  // -- Search --\n  const searchForm = document.getElementById('searchForm');"
    updates_marker = "\n\n  // -- Updates --"
    fstart = js.index(form_marker)
    fend = js.index(updates_marker, fstart)
    js = js[:fstart] + NEW_SEARCH_FORM + js[fend:]
    return js
