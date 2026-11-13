"use strict";

document.querySelectorAll("[data-review-decision]").forEach(select => {
  const note = select.closest(".review-decision").querySelector("textarea");
  const update = () => { note.required = select.value !== "pending"; };
  select.addEventListener("change", update);
  update();
});
