document.addEventListener('DOMContentLoaded', () => {
  const input = document.getElementById('replay-file');
  if (!input) return;
  input.addEventListener('change', () => {
    const file = input.files[0];
    const label = document.getElementById('file-name');
    if (!file) {
      label.textContent = 'No video selected';
      label.classList.remove('too-large');
      return;
    }
    label.textContent = `${file.name} · ${(file.size / 1024 / 1024).toFixed(1)} MB`;
    label.classList.toggle('too-large', file.size > 250 * 1024 * 1024);
  });
});
