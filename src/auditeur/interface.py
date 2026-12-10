"""Interface locale de validation (FastAPI) — module « vérification de l'extraction ».

Application web servie uniquement sur 127.0.0.1. Elle ne charge aucune
ressource extérieure (ni CDN, ni image du site audité) : les pages et images
du site ne s'ouvrent que sur un clic explicite, dans un nouvel onglet.
"""

from __future__ import annotations

import html
import sqlite3
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .base import connecter
from .espace import chemin_base
from .validation import (LIBELLES, Groupe, avancement, avis_courants, construire_groupes, enregistrer_avis,
                         exporter_avis, valider_regle)

h = html.escape

STYLE = """
:root{--fond:#f4f5f7;--carte:#fff;--texte:#1c2230;--doux:#5b6475;--ligne:#e3e6eb;--bleu:#2456c7;--vert:#17663a;--rouge:#b42318;--ambre:#8a5a00}
*{box-sizing:border-box}body{font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--fond);color:var(--texte)}
header{background:#1c2230;color:#fff;padding:16px 28px;display:flex;align-items:center;gap:24px;position:sticky;top:0;z-index:2}
header h1{font-size:18px;margin:0}header a{color:#fff;text-decoration:none;opacity:.85}header .droite{margin-left:auto;display:flex;gap:16px;align-items:center}
main{max-width:1180px;margin:22px auto;padding:0 22px}
h2{font-size:16px;margin:26px 0 10px}.note{color:var(--doux);font-size:13px}
.grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}
.carte{background:var(--carte);border:1px solid var(--ligne);border-radius:10px;padding:14px 16px;display:block;color:inherit;text-decoration:none}
.carte:hover{border-color:var(--bleu)}.carte b{display:block;margin-bottom:4px}
.barre{height:6px;background:#e9ecf1;border-radius:4px;margin:8px 0 4px;overflow:hidden}.barre i{display:block;height:100%;background:var(--vert)}
.pastille{display:inline-block;padding:0 8px;border-radius:10px;font-size:12px;font-weight:600}
.exc{background:#fff3d6;color:var(--ambre)}.ok{background:#e3f4e8;color:var(--vert)}.ko{background:#fde5e3;color:var(--rouge)}.neutre{background:#eef0f3;color:#4a5263}
.regle{background:var(--carte);border:1px solid var(--ligne);border-radius:10px;padding:14px 16px;margin-bottom:14px}
table{border-collapse:collapse;width:100%;background:var(--carte);border:1px solid var(--ligne);border-radius:10px;overflow:hidden}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-top:1px solid var(--ligne);font-size:13px}th{background:#fafbfc;color:var(--doux);font-weight:600}
tr.exception td:first-child{border-left:3px solid #f0b429}
button{font:inherit;font-size:12px;border:1px solid var(--ligne);background:#fff;border-radius:6px;padding:3px 9px;cursor:pointer;margin:1px}
button:hover{border-color:var(--bleu)}button.actif{background:var(--bleu);color:#fff;border-color:var(--bleu)}
button.principal{background:var(--vert);color:#fff;border-color:var(--vert);font-size:13px;padding:6px 14px}
input[type=text]{font:inherit;font-size:12px;border:1px solid var(--ligne);border-radius:6px;padding:3px 6px;width:100%;margin-top:4px}
details summary{cursor:pointer;color:var(--bleu);font-size:12px}pre{white-space:pre-wrap;font-size:12px;background:var(--fond);padding:8px;border-radius:6px;max-height:320px;overflow:auto}
.barre-lot{position:sticky;top:58px;background:#fffbe8;border:1px solid #f0d78c;border-radius:8px;padding:8px 12px;margin-bottom:10px;display:none}
.filtres{margin:8px 0}.filtres button{font-size:12px}
"""

SCRIPT = """
async function poster(url, corps){
  const r = await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(corps)});
  if(!r.ok){alert('Erreur : '+await r.text());throw new Error();}
  return r.json();
}
document.addEventListener('click', async (ev)=>{
  const b = ev.target.closest('button[data-valeur]');
  if(b){
    const ligne = b.closest('tr'); const com = ligne.querySelector('input[type=text]');
    await poster('/api/avis',{type_cible:ligne.dataset.type,cible:ligne.dataset.cible,valeur:b.dataset.valeur,commentaire:com?com.value:''});
    ligne.querySelectorAll('button[data-valeur]').forEach(x=>x.classList.toggle('actif',x===b));
    ligne.dataset.fait='1'; majCompteur(); return;
  }
  const r = ev.target.closest('button[data-regle]');
  if(r){ if(!confirm(r.dataset.confirm)) return; const res = await poster('/api/regle',{cle:r.dataset.regle}); alert(res.n+' élément(s) validé(s) avec la règle.'); location.reload(); return; }
  const l = ev.target.closest('button[data-lot]');
  if(l){
    const lignes=[...document.querySelectorAll('tr input.choix:checked')].map(c=>c.closest('tr'));
    if(!lignes.length){alert('Cochez au moins une ligne.');return;}
    await poster('/api/lot',{type_cible:lignes[0].dataset.type,cibles:lignes.map(x=>x.dataset.cible),valeur:l.dataset.lot});
    location.reload(); return;
  }
  const f = ev.target.closest('button[data-filtre]');
  if(f){ const v=f.dataset.filtre; document.querySelectorAll('tbody tr').forEach(tr=>{
      tr.style.display = (v==='tout'||(v==='a_faire'&&tr.dataset.fait!=='1')||(v==='exceptions'&&tr.classList.contains('exception')))?'':'none';});
    document.querySelectorAll('button[data-filtre]').forEach(x=>x.classList.toggle('actif',x===f)); }
});
document.addEventListener('change', ev=>{ if(ev.target.matches('input.choix, input#tout')){
  if(ev.target.id==='tout') document.querySelectorAll('input.choix').forEach(c=>{if(c.closest('tr').style.display!=='none')c.checked=ev.target.checked;});
  const n=document.querySelectorAll('input.choix:checked').length; const bl=document.querySelector('.barre-lot');
  if(bl){bl.style.display=n?'block':'none'; bl.querySelector('span').textContent=n+' sélectionnée(s)';} }});
function majCompteur(){ const t=document.querySelectorAll('tbody tr').length, f=document.querySelectorAll('tbody tr[data-fait="1"]').length;
  const c=document.getElementById('compteur'); if(c) c.textContent=f+' / '+t+' traités'; }
"""


def _page(titre: str, collecte: str, corps: str) -> HTMLResponse:
    return HTMLResponse(
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'><title>{h(titre)}</title>"
        f"<style>{STYLE}</style></head><body><header><h1><a href='/'>Validation de l'extraction</a></h1>"
        f"<span class=note style='color:#cfd5df'>Collecte « {h(collecte)} »</span><div class=droite>"
        "<a href='/export.csv'>Exporter les avis (CSV)</a></div></header>"
        f"<main>{corps}</main><script>{SCRIPT}</script></body></html>")


def _lien(url: str, texte: str) -> str:
    if not url:
        return h(texte)
    return f"<a href='{h(url)}' target='_blank' rel='noopener noreferrer'>{h(texte)}</a>"


def creer_app(espace: Path, collecte_id: str, auteur: str = "") -> FastAPI:
    app = FastAPI(title="Validation de l'extraction", docs_url=None, redoc_url=None, openapi_url=None)

    def cx() -> sqlite3.Connection:
        return connecter(chemin_base(espace))

    etat: dict[str, list[Groupe]] = {}

    def groupes() -> list[Groupe]:
        if "g" not in etat:
            c = cx()
            try:
                etat["g"] = construire_groupes(c, espace, collecte_id)
            finally:
                c.close()
        return etat["g"]

    def groupe(cle: str) -> Groupe:
        for g in groupes():
            if g.cle == cle:
                return g
        raise HTTPException(404, "Groupe inconnu")

    @app.get("/", response_class=HTMLResponse)
    def accueil():
        c = cx()
        avis = avis_courants(c, collecte_id)
        c.close()
        familles: dict[str, list[str]] = {}
        total_f = total_n = 0
        for g in groupes():
            faits, n = avancement(g, avis)
            total_f, total_n = total_f + faits, total_n + n
            exc = sum(1 for e in g.elements if e.exception)
            familles.setdefault(g.famille, []).append(
                f"<a class=carte href='/groupe?cle={quote(g.cle)}'><b>{h(g.titre)}</b>"
                f"<span class=note>{n} élément(s)</span> "
                + (f"<span class='pastille exc'>{exc} exception(s)</span>" if exc and g.choix_groupe else "")
                + f"<div class=barre><i style='width:{100 * faits // max(n, 1)}%'></i></div>"
                f"<span class=note>{faits} / {n} traités</span></a>")
        corps = (f"<p class=note>{total_f} / {total_n} éléments traités. Les règles communes se valident en une fois ; "
                 "les exceptions restent à trancher une par une. Aucun lien ne s'ouvre sans votre clic.</p>"
                 + "".join(f"<h2>{h(f)}</h2><div class=grille>{''.join(c)}</div>" for f, c in familles.items()))
        return _page("Validation", collecte_id, corps)

    @app.get("/groupe", response_class=HTMLResponse)
    def page_groupe(cle: str):
        g = groupe(cle)
        c = cx()
        avis = avis_courants(c, collecte_id)
        c.close()
        ordinaires = [e for e in g.elements if not e.exception]
        sans_avis = [e for e in ordinaires if (e.type_cible, e.cible) not in avis]
        regle = ""
        if g.choix_groupe and sans_avis:
            regle = (f"<p><button class=principal data-regle='{h(g.cle)}' data-confirm='Valider la règle pour "
                     f"{len(sans_avis)} élément(s) ordinaire(s) ? Les exceptions ne seront pas touchées.'>Valider la règle "
                     f"pour les {len(sans_avis)} élément(s) ordinaire(s)</button></p>")
        lot = ""
        if g.elements and g.elements[0].type_cible in ("nature_image", "observation", "repetition", "zone",
                                                       "fonction_image", "controle"):
            lot = ("<div class=barre-lot><span></span> — appliquer à la sélection : "
                   + "".join(f"<button data-lot='{v}'>{h(LIBELLES.get(v, v))}</button>" for v in g.choix) + "</div>")
        lignes = []
        for e in g.elements:
            courant = avis.get((e.type_cible, e.cible))
            valeur = courant["valeur"] if courant else ""
            fait = bool(courant) and not (e.type_cible == "nature_image" and valeur == "non_determinee")
            boutons = "".join(
                f"<button data-valeur='{v}' class='{'actif' if v == valeur else ''}'>{h(LIBELLES.get(v, v))}</button>"
                for v in g.choix)
            detail = (f"<details><summary>détail</summary><pre>{h(e.detail)}</pre></details>"
                      if len(e.detail) > 140 or "\n" in e.detail else f"<span class=note>{h(e.detail)}</span>")
            lignes.append(
                f"<tr class='{'exception' if e.exception else ''}' data-type='{h(e.type_cible)}' "
                f"data-cible='{h(e.cible)}' data-fait='{'1' if fait else ''}'>"
                f"<td><input type=checkbox class=choix></td>"
                f"<td>{_lien(e.page, e.page.split('://', 1)[-1].split('/', 1)[-1] or '/') if e.page.startswith('http') else h(e.page)}"
                f"{' <span class=\"pastille exc\">exception</span>' if e.exception and g.choix_groupe else ''}</td>"
                f"<td>{_lien(e.lien, e.libelle) if e.lien and e.lien != e.page else h(e.libelle)}</td>"
                f"<td><b>{h(LIBELLES.get(e.valeur, e.valeur))}</b><br>{detail}</td>"
                f"<td style='min-width:230px'>{boutons}<input type=text placeholder='commentaire (facultatif)' "
                f"value='{h(courant['commentaire']) if courant and not courant['commentaire'].startswith('validé avec') else ''}'></td></tr>")
        corps = (f"<p><a href='/'>← Tableau de bord</a></p><div class=regle><h2 style='margin-top:0'>{h(g.titre)}</h2>"
                 f"<p class=note>{h(g.regle)}</p>{regle}"
                 "<div class=filtres><button data-filtre=tout class=actif>Tout</button>"
                 "<button data-filtre=a_faire>À traiter</button><button data-filtre=exceptions>Exceptions</button> "
                 "<span id=compteur class=note></span></div></div>"
                 f"{lot}<table><thead><tr><th><input type=checkbox id=tout></th><th>Page</th><th>Élément</th>"
                 f"<th>Valeur extraite</th><th>Avis</th></tr></thead><tbody>{''.join(lignes)}</tbody></table>"
                 "<script>majCompteur()</script>")
        return _page(g.titre, collecte_id, corps)

    @app.post("/api/avis")
    async def api_avis(requete: Request):
        d = await requete.json()
        c = cx()
        try:
            enregistrer_avis(c, collecte_id, d["type_cible"], d["cible"], d["valeur"], d.get("commentaire", ""), auteur)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            c.close()
        return JSONResponse({"ok": True})

    @app.post("/api/lot")
    async def api_lot(requete: Request):
        d = await requete.json()
        c = cx()
        try:
            for cible in d["cibles"]:
                enregistrer_avis(c, collecte_id, d["type_cible"], cible, d["valeur"], "appliqué à une sélection", auteur)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            c.close()
        return JSONResponse({"ok": True, "n": len(d["cibles"])})

    @app.post("/api/regle")
    async def api_regle(requete: Request):
        d = await requete.json()
        c = cx()
        try:
            n = valider_regle(c, collecte_id, groupe(d["cle"]), auteur)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        finally:
            c.close()
        return JSONResponse({"ok": True, "n": n})

    @app.get("/export.csv")
    def export():
        c = cx()
        contenu = exporter_avis(c, collecte_id)
        c.close()
        return Response(("﻿" + contenu).encode("utf-8"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename=validation_{collecte_id}.csv"})

    return app


def lancer(espace: Path, collecte_id: str, port: int = 8765, auteur: str = "") -> None:
    import uvicorn

    c = connecter(chemin_base(espace))
    if not c.execute("SELECT 1 FROM collecte WHERE id = ?", (collecte_id,)).fetchone():
        raise ValueError(f"Collecte inconnue : {collecte_id}")
    c.close()
    print(f"Interface de validation : http://127.0.0.1:{port}/  (Ctrl+C pour arrêter)")
    uvicorn.run(creer_app(espace, collecte_id, auteur), host="127.0.0.1", port=port, log_level="warning")

