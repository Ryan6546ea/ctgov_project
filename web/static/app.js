"use strict";
const form = document.getElementById("filter-form");
if (form) {
  const keyword = document.getElementById("keyword");
  const country = document.getElementById("country-input");
  const condition = document.getElementById("condition-input");
  const choices = document.getElementById("condition-options");
  const hint = document.getElementById("condition-feedback");
  const submit = document.getElementById("search-submit");
  const removals = document.querySelectorAll("[data-remove-filter]");
  let timer, pendingRequest, activeOption = -1;

  function updateRemovalButtons() {
    const data = new FormData(form);
    for (const button of removals) {
      button.disabled = !data.getAll(button.dataset.removeFilter).includes(button.value);
    }
  }

  function closeChoices() {
    clearTimeout(timer);
    pendingRequest?.abort();
    choices.replaceChildren();
    choices.hidden = true;
    condition.setAttribute("aria-expanded", "false");
    condition.removeAttribute("aria-activedescendant");
    activeOption = -1;
    hint.textContent = "";
  }

  function addSelection(input, value) {
    if (!value) return;
    const chips = document.getElementById(input.name + "-chips");
    if (![...chips.querySelectorAll("input")].some(item => item.value === value)) {
      const chip = document.createElement("span");
      chip.className = "chip";
      const field = document.createElement("input");
      field.type = "hidden";
      field.name = input.name;
      field.value = value;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "remove-chip";
      remove.textContent = "×";
      remove.setAttribute("aria-label", "Remove " + value);
      chip.append(field, value, remove);
      chips.append(chip);
    }
    input.value = "";
    if (input === condition) closeChoices();
    updateRemovalButtons();
  }

  country.addEventListener("change", () => addSelection(country, country.value));
  condition.addEventListener("input", () => {
    closeChoices();
    const term = condition.value;
    if (!term) return;
    timer = setTimeout(async () => {
      const controller = new AbortController();
      pendingRequest = controller;
      try {
        const response = await fetch("/api/conditions?q=" + encodeURIComponent(term), {signal: controller.signal});
        if (!response.ok) throw new Error("Suggestions unavailable");
        const {labels} = await response.json();
        if (controller.signal.aborted || condition.value !== term) return;
        labels.forEach((value, index) => {
          const option = document.createElement("li");
          option.id = "condition-option-" + index;
          option.setAttribute("role", "option");
          option.setAttribute("aria-selected", "false");
          option.textContent = value;
          choices.append(option);
        });
        choices.hidden = !labels.length;
        condition.setAttribute("aria-expanded", String(Boolean(labels.length)));
        if (!labels.length) hint.textContent = "No suggestions. You can search for an exact label.";
      } catch (error) {
        if (!controller.signal.aborted) hint.textContent = "Suggestions unavailable. You can still enter an exact label.";
      }
    }, 250);
  });
  condition.addEventListener("blur", closeChoices);
  choices.addEventListener("mousedown", event => event.preventDefault());
  choices.addEventListener("click", event => {
    const option = event.target.closest('[role="option"]');
    if (option) addSelection(condition, option.textContent);
  });
  condition.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      closeChoices();
    } else if (event.key === "Enter" && condition.value) {
      event.preventDefault();
      const option = choices.children[activeOption];
      addSelection(condition, option ? option.textContent : condition.value);
    } else if (choices.children.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      const last = choices.children.length - 1;
      choices.children[activeOption]?.setAttribute("aria-selected", "false");
      activeOption = event.key === "ArrowDown" ? Math.min(activeOption + 1, last)
                                             : activeOption < 0 ? last : Math.max(activeOption - 1, 0);
      const option = choices.children[activeOption];
      option.setAttribute("aria-selected", "true");
      condition.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({block: "nearest"});
    }
  });

  function removeField(field) {
    if (field.type === "hidden") {
      (field.closest(".chip") || field).remove();
    } else if (field.type === "checkbox") {
      field.checked = false;
    } else {
      field.value = field.name === "population" ? "all" : "";
    }
  }
  form.addEventListener("click", event => {
    const chip = event.target.closest(".remove-chip")?.closest(".chip");
    if (chip) {
      const input = document.getElementById(chip.querySelector("input").name + "-input");
      chip.remove();
      input.focus();
      updateRemovalButtons();
    }
  });
  for (const button of removals) {
    button.addEventListener("click", () => {
      for (const field of [...form.elements]) {
        if (field.name === button.dataset.removeFilter && field.value === button.value) removeField(field);
      }
      updateRemovalButtons();
    });
  }
  form.addEventListener("input", updateRemovalButtons);
  form.addEventListener("change", updateRemovalButtons);
  keyword.addEventListener("input", updateRemovalButtons);
  form.addEventListener("submit", () => {
    if (condition.value) addSelection(condition, condition.value);
    submit.textContent = "Searching…";
    submit.disabled = true;
    form.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", () => {
    submit.textContent = "Search";
    submit.disabled = false;
    form.removeAttribute("aria-busy");
    updateRemovalButtons();
  });
}

function revealSource(hash) {
  if (!hash || hash.length > 100) return;
  const record = document.getElementById(hash.slice(1));
  if (record) {
    for (let node = record; node; node = node.parentElement) {
      if (node.tagName === "DETAILS") node.open = true;
    }
    record.scrollIntoView({block: "start"});
  }
}

revealSource(location.hash);

const distribution = document.querySelector(".distribution-options");
if (distribution) {
  distribution.querySelector("button").hidden = true;
  distribution.querySelector("select").addEventListener("change", () => distribution.requestSubmit());
}
