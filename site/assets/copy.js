for (const button of document.querySelectorAll('.snippet button')) {
  const code = button.previousElementSibling;
  const label = button.querySelector('span');
  const original = label.textContent;
  const lang = document.documentElement.lang;
  const zh = lang.startsWith('zh');
  const hans = lang === 'zh-Hans';
  const status = document.createElement('span');
  status.className = 'copy-status';
  status.setAttribute('aria-live', 'polite');
  label.removeAttribute('aria-live');
  button.after(status);
  let timer;
  button.hidden = false;
  button.addEventListener('click', async () => {
    clearTimeout(timer);
    status.textContent = '';
    try {
      await navigator.clipboard.writeText(code.textContent);
      label.textContent = hans ? '已复制' : zh ? '已複製' : 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      label.textContent = hans ? '请手动复制' : zh ? '請手動複製' : 'Copy manually';
    }
    status.textContent = label.textContent;
    timer = setTimeout(() => { label.textContent = original; }, 3000);
  });
}
