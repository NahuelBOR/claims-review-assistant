for (const form of document.querySelectorAll(".decision-editor form")) {
  const action = form.elements.namedItem("action");
  const source = form.elements.source_index;
  const correction = form.elements.corrected_value;

  function syncFields() {
    const needsSource = action.value !== "request_documents";
    const needsCorrection = action.value === "correct";

    for (const field of form.querySelectorAll("[data-source-field]")) {
      field.hidden = !needsSource;
    }
    if (source) source.disabled = !needsSource;

    const correctionField = form.querySelector("[data-correction-field]");
    if (correctionField && correction) {
      correctionField.hidden = !needsCorrection;
      correction.disabled = !needsCorrection;
      correction.required = needsCorrection;
    }
  }

  action.addEventListener("change", syncFields);
  syncFields();
}
