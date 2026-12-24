// Formulier opslaan en modellen verwijderen via de API.
const el = (id) => document.getElementById(id);
const GEEN_VERBINDING = "Geen verbinding met de server. Probeer het opnieuw.";

// Zet een foutantwoord van de API om naar { veld, melding }.
async function leesFout(antwoord) {
  const { detail } = await antwoord.json().catch(() => ({}));
  if (Array.isArray(detail)) {
    // Fout uit de controle van Pydantic
    return { veld: detail[0].loc.at(-1), melding: "Vul dit veld goed in." };
  }
  return detail?.melding ? detail : { veld: null, melding: "Er ging iets mis op de server." };
}

const formulier = el("model-formulier");
formulier?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const velden = formulier.elements;
  const id = formulier.dataset.id;
  for (const veld of velden) veld.removeAttribute("aria-invalid");
  el("formulier-fout").textContent = "";

  const model = {
    naam: velden.naam.value,
    versie: velden.versie.value,
    taaktype_id: velden.taaktype_id.value,
    map_pad: velden.map_pad.value,
    loader: velden.loader.value,
    vram_gb: velden.vram_gb.value,
    licentie: velden.licentie.value,
    bron_url: velden.bron_url.value.trim() || null,
    actief: velden.actief.checked,
  };
  try {
    const antwoord = await fetch(id ? `/modellen/${id}` : "/modellen", {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(model),
    });
    if (antwoord.ok) return location.assign("/beheer/modellen");

    const { veld, melding } = await leesFout(antwoord);
    const invoer = veld && velden[veld];
    // De eerste regel van het label is de naam van het veld.
    const label = invoer ? invoer.closest("label").firstChild.textContent.trim() + ": " : "";
    el("formulier-fout").textContent = label + melding;
    invoer?.setAttribute("aria-invalid", "true");
    invoer?.focus();
  } catch {
    el("formulier-fout").textContent = GEEN_VERBINDING;
  }
});

const dialoog = el("verwijder-dialoog");
let teVerwijderen = null;

for (const knop of document.querySelectorAll("[data-verwijder]")) {
  knop.addEventListener("click", () => {
    const { verwijder, naam, gebruikt } = knop.dataset;
    teVerwijderen = verwijder;
    el("dialoog-titel").textContent = gebruikt ? `${naam} is nog in gebruik` : `${naam} verwijderen?`;
    el("dialoog-tekst").textContent = gebruikt
      ? `Kies eerst een ander model bij: ${gebruikt}.`
      : "Het model verdwijnt uit het magazijn. De bestanden blijven op de server staan.";
    el("dialoog-fout").textContent = "";
    el("bevestig").hidden = Boolean(gebruikt);
    el("sluit").textContent = gebruikt ? "Sluiten" : "Annuleren";
    dialoog.showModal();
  });
}
el("sluit").addEventListener("click", () => dialoog.close());
el("bevestig").addEventListener("click", async () => {
  try {
    const antwoord = await fetch(`/modellen/${teVerwijderen}`, { method: "DELETE" });
    if (antwoord.ok) return location.assign("/beheer/modellen");
    el("dialoog-fout").textContent = (await leesFout(antwoord)).melding;
  } catch {
    el("dialoog-fout").textContent = GEEN_VERBINDING;
  }
});

// Spraak maken: het testscherm van een model en de template Tekst voorlezen.
const spraak = el("spraak-formulier");
spraak?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const knop = spraak.querySelector("button");
  const audio = el("spraak-audio");
  const download = el("spraak-download"); // staat niet op het testscherm
  const invoer = { tekst: spraak.elements.tekst.value };
  if (spraak.elements.stem) invoer.stem = spraak.querySelector("[name=stem]:checked").value;
  knop.disabled = true;
  el("spraak-fout").textContent = "";
  el("spraak-status").textContent = "Bezig met spraak maken...";
  try {
    const antwoord = await fetch(spraak.dataset.url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(invoer),
    });
    if (antwoord.ok) {
      URL.revokeObjectURL(audio.src);
      audio.src = URL.createObjectURL(await antwoord.blob());
      audio.hidden = false;
      if (download) {
        download.href = audio.src;
        download.hidden = false;
      }
      el("spraak-status").textContent = "Klaar.";
    } else {
      el("spraak-fout").textContent = (await leesFout(antwoord)).melding;
      el("spraak-status").textContent = "";
    }
  } catch {
    el("spraak-fout").textContent = GEEN_VERBINDING;
    el("spraak-status").textContent = "";
  }
  knop.disabled = false;
});

// Nieuwe video: stuurt de afbeelding en tekst en opent daarna de video.
async function stuurFormulier(formulier, url) {
  const knop = formulier.querySelector("button:not([type=button])");
  const fout = formulier.querySelector(".fout");
  knop.disabled = true;
  fout.textContent = "";
  try {
    const antwoord = await fetch(url, { method: "POST", body: new FormData(formulier) });
    if (antwoord.ok) return antwoord;
    fout.textContent = (await leesFout(antwoord)).melding;
  } catch {
    fout.textContent = GEEN_VERBINDING;
  }
  knop.disabled = false;
}

const nieuweVideo = el("video-formulier");
nieuweVideo?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const antwoord = await stuurFormulier(nieuweVideo, nieuweVideo.dataset.url);
  if (antwoord) location.assign(`/videos/${(await antwoord.json()).id}`);
});

// Videoscherm. Alleen kaarten die veranderen worden vervangen,
// zodat wat je in een andere scene typt blijft staan.
const videoscherm = el("video");

async function ververs() {
  const antwoord = await fetch(location.pathname, { cache: "no-store" });
  if (!antwoord.ok) return;
  const nieuw = new DOMParser().parseFromString(await antwoord.text(), "text/html").getElementById("video");
  const oud = new Map([...videoscherm.children].map((k) => [k.dataset.blok, k]));
  [...nieuw.children].forEach((kaart, plek) => {
    let huidig = oud.get(kaart.dataset.blok);
    oud.delete(kaart.dataset.blok);
    if (!huidig || huidig.dataset.stand !== kaart.dataset.stand) {
      huidig?.remove();
      huidig = kaart;
    }
    if (videoscherm.children[plek] !== huidig) videoscherm.insertBefore(huidig, videoscherm.children[plek] ?? null);
  });
  oud.forEach((kaart) => kaart.remove());
  videoscherm.dataset.bezig = nieuw.dataset.bezig;
}

if (videoscherm) {
  let bezigMetVerversen = false;
  setInterval(async () => {
    if (videoscherm.dataset.bezig !== "ja" || bezigMetVerversen) return;
    bezigMetVerversen = true;
    await ververs().catch(() => {});
    bezigMetVerversen = false;
  }, 1500);

  videoscherm.addEventListener("click", async (e) => {
    const knop = e.target.closest("[data-actie]");
    if (!knop) return;
    knop.disabled = true;
    el("video-fout").textContent = "";
    try {
      const antwoord = await fetch(knop.dataset.actie, { method: "POST" });
      if (!antwoord.ok) el("video-fout").textContent = (await leesFout(antwoord)).melding;
      await ververs();
    } catch {
      el("video-fout").textContent = GEEN_VERBINDING;
    }
    knop.disabled = false;
  });

  videoscherm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const formulier = e.target;
    if (await stuurFormulier(formulier, formulier.dataset.opnieuw)) await ververs().catch(() => location.reload());
  });
}
