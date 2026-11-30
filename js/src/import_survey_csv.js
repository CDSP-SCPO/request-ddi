import Swal from "sweetalert2";

function showOverlay(overlay) {
  overlay?.classList.add("show");
}

function hideOverlay(overlay) {
  overlay?.classList.remove("show");
}

// Échappe une chaîne avant de l'injecter dans du HTML (Swal `html:`) : les messages
// d'erreur embarquent des chaînes fournies par l'utilisateur (nom de fichier, contenu du CSV).
function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

function showErrorAlert(data) {
  const details = data.errors?.length
    ? data.errors.map(escapeHtml).join("<br>")
    : escapeHtml(data.message);

  Swal.fire({
    icon: "error",
    title: "Erreur",
    html: `<strong>${escapeHtml(data.message)}</strong><br><br><div style="text-align:left">${details}</div>`,
  });
}

function showSuccessAlert(message) {
  Swal.fire({ icon: "success", title: "Succès", text: message }).then(() => {
    window.location = "/import/status/";
  });
}

function showPartialSuccessAlert(data) {
  const importData = data.data?.[0] ?? {};
  const allSkipped = (importData.num_surveys ?? 0) === 0;
  const skipped = data.errors?.filter((e) => e.startsWith("Doublon ignoré")) ?? [];
  const others = data.errors?.filter((e) => !e.startsWith("Doublon ignoré")) ?? [];

  Swal.fire({
    icon: "warning",
    title: allSkipped ? "Aucun import effectué" : "Import partiel",
    html: `
      <strong>${escapeHtml(data.message)}</strong><br><br>
      ${skipped.length > 0 ? `<strong>Doublons ignorés (cochez "Ignorer les doublons" pour forcer l'import) :</strong><br>${skipped.map((e) => escapeHtml(e.replace("Doublon ignoré : ", ""))).join("<br>")}<br><br>` : ""}
      ${others.length > 0 ? `<strong>Erreurs :</strong><br>${others.map(escapeHtml).join("<br>")}` : ""}
    `,
  }).then(() => {
    if (!allSkipped) {
      window.location = "/import/status/";
    }
  });
}

function handleResponse(data, overlay) {
  hideOverlay(overlay);

  if (data.status === "success") {
    showSuccessAlert(data.message);
  } else if (data.status === "partial_success") {
    showPartialSuccessAlert(data);
  } else {
    showErrorAlert(data);
  }
}

function handleSubmit(event) {
  event.preventDefault();

  const form = event.currentTarget;
  const overlay = document.getElementById("overlay");
  const files = form.querySelector("input[name=\"csv_file\"]")?.files;

  if (!files || files.length === 0) {
    Swal.fire({
      icon: "warning",
      title: "Aucun fichier sélectionné",
      text: "Veuillez sélectionner un fichier CSV avant d'envoyer.",
    });
    return;
  }

  showOverlay(overlay);
  fetch(form.action, { method: "POST", body: new FormData(form) })
    .then((response) => response.json())
    .then((data) => handleResponse(data, overlay))
    .catch((err) => {
      hideOverlay(overlay);
      Swal.fire({ icon: "error", title: "Erreur", text: `Impossible d'envoyer le fichier : ${err}` });
    });
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("surveyCsvUploadForm")?.addEventListener("submit", handleSubmit);
});
