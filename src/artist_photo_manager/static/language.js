document.querySelectorAll(".language-select").forEach((select) => {
  select.addEventListener("change", () => select.form?.requestSubmit());
});
