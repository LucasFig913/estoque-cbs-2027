(() => {
  try {
    if (localStorage.getItem('concilia-theme') === 'dark') {
      document.documentElement.dataset.theme = 'dark';
    }
  } catch { /* Preferência opcional em abas privadas. */ }
})();
