/**
 * 研路 · 学院试点原型 轻量交互
 *
 * 演示优先的三条原则：
 * 1. 危险操作必须二次确认（取消志愿 / 婉拒 / 解约 / 关窗口 / 归档）。
 * 2. 错误提示不自动消失 —— 演示时一闪而过等于没提示。
 * 3. 表单提交后按钮立即禁用，避免手抖点两下造成重复提交。
 */
document.addEventListener('DOMContentLoaded', function () {
  // ---------- 消息提示 ----------
  // 成功 / 普通提示 5 秒后淡出；错误与警告留到用户手动关闭
  document.querySelectorAll('.alert').forEach(function (msg) {
    const isError = msg.classList.contains('alert-error')
      || msg.classList.contains('alert-warning');

    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'alert-close';
    close.setAttribute('aria-label', '关闭提示');
    close.textContent = '×';
    close.addEventListener('click', function () { msg.remove(); });
    msg.appendChild(close);

    if (isError) return;
    setTimeout(function () {
      msg.style.transition = 'opacity 0.4s';
      msg.style.opacity = '0';
      setTimeout(function () { msg.remove(); }, 400);
    }, 5000);
  });

  // ---------- 自我介绍实时字数统计 ----------
  document.querySelectorAll('.intro-textarea').forEach(function (ta) {
    const form = ta.closest('.intro-form');
    const counter = form && form.querySelector('.char-count');
    if (!counter) return;
    const numEl = counter.querySelector('b');
    function updateCount() {
      const len = ta.value.trim().length;
      if (numEl) numEl.textContent = len;
      counter.classList.toggle('ok', len >= 20);
    }
    ta.addEventListener('input', updateCount);
    updateCount();
  });

  // ---------- 驳回理由表单展开 / 收起 ----------
  document.querySelectorAll('.reject-toggle').forEach(function (btn) {
    btn.addEventListener('click', function () {
      const form = document.getElementById(btn.dataset.target);
      if (form) form.style.display = 'block';
    });
  });
  document.querySelectorAll('.reject-cancel').forEach(function (btn) {
    btn.addEventListener('click', function () {
      const form = btn.closest('.reject-form');
      if (form) form.style.display = 'none';
    });
  });

  // ---------- 纠错页：切换字段时联动显示当前值 ----------
  const fieldSelect = document.getElementById('field_key');
  const oldValueBox = document.getElementById('old-value');
  if (fieldSelect && oldValueBox) {
    function syncCurrent() {
      const opt = fieldSelect.selectedOptions[0];
      oldValueBox.textContent = (opt && opt.dataset.current) || '（空）';
    }
    fieldSelect.addEventListener('change', syncCurrent);
    syncCurrent();
  }

  // ---------- 意向编辑：标签胶囊点选高亮 ----------
  document.querySelectorAll('.check-pill input').forEach(function (box) {
    box.addEventListener('change', function () {
      box.closest('.check-pill').classList.toggle('checked', box.checked);
    });
  });

  // ---------- 简历 / 互评：可勾选的观察标签高亮 ----------
  document.querySelectorAll('.tag-opt input').forEach(function (box) {
    box.addEventListener('change', function () {
      box.closest('.tag-opt').classList.toggle('selected', box.checked);
    });
  });

  // ---------- 危险操作二次确认 ----------
  // 用法：<form data-confirm="确定要……吗？"> 或 <button data-confirm="…">
  document.querySelectorAll('form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!window.confirm(form.dataset.confirm)) {
        e.preventDefault();
      }
    });
  });
  document.querySelectorAll('button[data-confirm]').forEach(function (btn) {
    btn.addEventListener('click', function (e) {
      if (!window.confirm(btn.dataset.confirm)) {
        e.preventDefault();
        e.stopPropagation();
      }
    });
  });

  // ---------- 防重复提交 ----------
  // 提交后立刻把按钮置为「处理中」，避免演示时手抖连点造成两次写入。
  // 刻意不用 disabled：禁用会让按钮的 name/value 不参与提交，
  // 「接收 / 驳回」「保存 / 发布」这类靠按钮值区分动作的表单会直接失效。
  document.querySelectorAll('form').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (e.defaultPrevented) return;             // 二次确认被取消
      if (form.dataset.submitting === '1') {
        e.preventDefault();
        return;
      }
      form.dataset.submitting = '1';
      const btn = e.submitter || form.querySelector('button[type="submit"]');
      if (btn && !btn.dataset.noLock) btn.classList.add('is-busy');
      // 兜底：万一提交被浏览器拦截（必填项未填等），4 秒后恢复可点
      setTimeout(function () {
        form.dataset.submitting = '';
        if (btn) btn.classList.remove('is-busy');
      }, 4000);
    });
  });

});
