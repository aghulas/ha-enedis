# Enedis recurring publications (flux R6X) — what we know

Sources: Enedis guide *« Guide d'implémentation des flux R6X via compte client entreprise, de
publication récurrente de données de mesures : R63 (courbe de charge), R64 (index) »*, v2.0 (29/11/2023),
enedis.fr/media/3751/download; note **Enedis-MOP-CF_080E** v1 (15/09/2025; replaces, unchanged,
**Enedis-NOI-CF_107E** v3 of 11/09/2024 — decryption of documents sent on a business customer's digital
channels), enedis.fr/media/2009/download. Both read on 2026-11-18. Points the documents do **not**
settle are listed under "Open questions" — to calibrate on the first real file.

## Setup (user side, business account administrator)

- Subscriptions ("abonnements") to recurring publications: R63 (load curve) and/or R64 (index);
  frequency Q (daily) / H (weekly) / M (monthly); format JSON or CSV (CSV only below 100 PRM); for > 36 kVA
  curves, `BRUT` or `BEST` (estimated/corrected included).
- Taken into account within **72 h**, then associable to a **digital channel**: e-mail or FTP. Outside
  the business account, files are **encrypted (AES-256, dynamic IV)**; the key is created with the
  channel in the business account.

### As seen in the business account (2026-11-18)

- *Vos données énergétiques → Les services de données → Recevoir vos données régulièrement →
  Paramétrer vos abonnements → Comptage supérieur à 36 kVA ou HTA*: one row per data type and
  frequency, CSV or JSON, a "S'abonner" switch, then *Enregistrer les modifications*.
- Rows offered above 36 kVA: **Index** (daily / weekly / monthly), **Courbe de charge brute** (daily /
  weekly / monthly), **Courbe de charge corrigée** (**weekly / monthly only — no daily**). So daily data
  is raw (`BRUT`); corrected data (`BEST`) comes at best once a week and overwrites it.
- *Vos abonnements* also lists the published files for download from the account itself.
- *Gestion de votre entreprise → Vos canaux numériques*: e-mail / FTP channels; each shows its key
  (masked, with a "Copier" button) and a "Générer une nouvelle clé" button.
- Sending a subscription to a channel is the "par e-mail/serveur FTP" link of its row, greyed out
  right after subscribing (expected to open after the activation delay).

## Delivery: who connects to whom

- The decryption note describes the data as *« contenues dans la pièce jointe d'un email, ou dans un
  fichier déposé sur un serveur FTP »* and *« émises sur les canaux de contacts définis dans la
  publication (adresse courriel et/ou serveur FTP) »*; the guide speaks of *« une émission de fichier
  en dehors du compte client entreprise, sur un canal numérique (courriel ou FTP) »*. On the FTP
  channel **Enedis is the client and deposits the files on a server the customer designates**.
- **Channel form, as read in the business account on 2026-11-27** (*Gestion de votre entreprise → Vos
  canaux numériques → Créer un nouveau canal numérique*): two channel types only, **« E-mail »** and
  **« Serveur FTP »**. The portal's notice says that only the **FTP protocol set in passive mode** is
  accepted, with an address of the form **`nomdudomaine:21/repertoire`**, and that **only port 21** is
  allowed. Fields: channel name (optional), FTP address (deposit folder), login, password. So no SFTP
  and no FTPS on Enedis' side: the deposit is plain, unencrypted FTP, to a server reachable from the
  Internet. Enedis' source addresses are not shown.
- Consequences for this integration (decision of 2026-11-27):
  - **Reference source: a local folder** fed with the archives downloaded from the business account
    (*Vos abonnements*). Those archives are plain zips (see "Seen on the first real files"), so no key
    and no decryption are involved. It is manual, and works on a site that accepts no incoming
    connection.
  - **SFTP / FTPS sources are optional**: they suppose a third-party server that receives Enedis'
    plain-FTP deposit and also offers SFTP or FTPS on the same folder, from which Home Assistant
    collects with an outgoing, encrypted connection. A shared web host that only offers SFTP (the
    case at the pilot site) cannot receive the deposit.
  - **E-mail channel**: not read (IMAP source removed: too complicated to operate).
  - **Decryption** (below) only matters for files sent on a channel; it is kept and tested, but the
    reference path never needs it.

## Archive and file names

`Enedis_<codeFlux>_<modePublication>_<typeDonnees>_<idDemande>_<SIREN>_<horodate>.zip` containing
`Enedis_<codeFlux>_<modePublication>_<typeDonnees>_<idDemande>_<numSequence>_<horodate>.<json|csv>`

- `codeFlux`: `R63A` curve > 36 kVA, `R63B` curve ≤ 36 kVA (Linky), `R64A` index > 36 kVA, `R64B` index Linky
- `modePublication`: `Q`, `H`, `M`; `typeDonnees`: `CdC` or `Index`; `numSequence`: 00001–99999;
  `horodate`: `AAAAMMJJHHMMSS`. One archive per SIREN and data type.
- Publication `type`: `immediat`, `heureFixe`, `filEau` (frequency `2H`, `4H`, `6H`, `12H`, `24H`);
  `dateDebut`/`dateFin` = acquisition window in Enedis' IS (several files per day possible).

## JSON structure (common)

Top level: `header` (1), `echeances` (0-1), `mesures` (array, 1-n).

- `header`: `siDemandeur` (LINCS), `typeDestinataire` (ENTREPRISE), `idDestinataire`, `codeFlux`,
  `idDemande`, `modePublication`, `idCanalContact` (in the class diagram, absent from the examples),
  `format` (JSON), `idPublication`, `publicationCrp` (`oui` / `non`). Key order is not stable.
- `echeances`: `type` (`immediat`, `heureFixe`, `filEau`), `horodateDebutPublication` (absent for
  `immediat`), `frequence` (`2H`…`24H`, `filEau` only).
- All timestamps are `AAAA-MM-JJ hh:mm:ss`, **without time zone**. Missing values are JSON `null`; in
  CSV they are the literal text `null`.

## R63 — load curve

CSV columns (`;`): PRM, Date de début, Date de fin, Grandeur physique, Grandeur métier, Etape métier,
Unité, Horodate, Valeur, Nature, Pas, Indice de vraisemblance, Etat complémentaire.
CSV example row: `<prm>;2023-09-19 06:00:00;2023-09-19 08:00:00;PA;CONS;BRUT;W;2023-09-18 00:00:00;100;R;PT5M;null;null`
(first column header is `Identifiant PRM`; no `tc` column in CSV).

JSON: `mesures[]` = `idPrm`, `etapeMetier`, `periode.dateDebut` / `periode.dateFin`, `modeCalcul`
(MESURE), `grandeur[]` (1-6) = `grandeurMetier`, `grandeurPhysique`, `unite`, `points[]`.
Point fields: `v` value (integer, **sent as a string** in the guide's example: `"v":"4000"`), `d`
timestamp, `p` step, `n` nature, `tc` completion type (BEST only, natures C / E), `iv`, `ec` (Linky only).

- `grandeurMetier`: `CONS` / `PROD`; `grandeurPhysique`: `PA` (W), `PRI` / `PRC` (VAr, > 36 kVA), `E`
  (V, > 36 kVA); `etapeMetier`: `BRUT` / `BEST`.
- `p`: `PT5M` for > 36 kVA (C1-C4); `PT10M/15M/30M/60M` for Linky.
- **Value = mean power over the step** → energy (Wh) = W × step(h).
- Natures `n`: B raw (Linky), R real (> 36 kVA), C corrected, D imported, E estimated, H rebuilt (clock
  change), P rebuilt + outage, S outage, T short outage, F outage start, G outage end.
- Completion types `tc` (BEST): F, G, N, H, I, O, J, K, L, C, A, M (see guide §3.3.1.2).

## R64 — indexes

CSV columns: PRM, Date de début, Date de fin, Grandeur physique, Grandeur métier, Unité, Horodate,
Contexte de relève, Type de relève, Motif de relève, Grille, Identifiant calendrier, Libellé calendrier,
Identifiant classe temporelle, Libellé classe temporelle, Cadran, Valeur, Indice de vraisemblance.
Example row (Linky): `<prm>;<début>;<fin>;EA;CONS;Wh;2023-09-19 00:00:00;COL;AQ;null;D;DI000003;null;HPB;Heures Pleines Saison Basse;IDX_EAS_D4;1221;0`
(no `Etape métier` column; grid is `D` / `F` in CSV, `Distributeur` / `Fournisseur` in JSON).

JSON: `mesures[]` = `idPrm`, `periode`, `contexte[]` (1-16) = `etapeMetier` (BRUT), `contexteReleve`,
`typeReleve`, `motifReleve`, `grandeur[]` (1-18) = `grandeurMetier`, `grandeurPhysique`, `unite`, then
either `cadranTotalisateur` (0-1, Linky totaliser: `codeCadran`, `valeur[]`) or `calendrier[]` =
`idCalendrier`, `libelleCalendrier`, `libelleGrille`, `classeTemporelle[]` (0-16) =
`idClasseTemporelle`, `libelleClasseTemporelle`, `codeCadran`, `valeur[]` = `d`, `v` (JSON number), `iv`.
In the guide's > 36 kVA example `codeCadran` is absent and the classes are `HPE`, `HPH`, `HCH`… → the
stable key of an index series is (grid, calendar, time class), not the dial.

- > 36 kVA: no totaliser; indexes per distributor (`D`) or supplier (`F`) grid, `codeCadran` like
  `EA1`, `EA2`…; contexts `FMR` (regular, with `RM` monthly / `RC` current), `CRD`, `CRI`, `RHF`
  (fixed-hour reading near midnight, meant to replace the others eventually); Linky: `COL`, `TOP`, `CRI`.
  Reading types: `AQ`, `AV`, `AS`, `AP` (Linky), `LC`, `RM`, `RC`.
- `grandeurPhysique` (> 36 kVA): `EA` Wh, `ER` / `ERC` / `ERI` VArh, **`PMA` max power reached (VA)**,
  **`DD` overrun duration (s)**, **`DE` overrun energy (Wh)**, **`DQ` quadratic overrun (Wh)**,
  `TF` operating time (s).

## Decryption (method "AES256 IV dyn")

- **AES-256, CBC mode, `PKCS5Padding`** (= PKCS#7 for a 16-byte block). Footnote of the note: "in case
  of anomaly, the padding can be removed" → we fall back to no-padding when unpadding fails but the
  plaintext still looks like a zip / JSON / CSV.
- **IV**: 128 random bits per file, stored in the **first 16 bytes** of the encrypted file; the AES
  blocks follow. Raw binary, no base64.
- **Key**: one symmetric key **per contact channel** (not per flux), shown in the business account
  ("Mes canaux de contact", key icon) as **64 hexadecimal characters**. Created with the channel,
  **replaced whenever the channel is modified** (later files use the new key). No validity period stated.
- Enedis' own tool writes the decrypted file next to the original with the prefix `lisible`.
- Flux covered since Feb. 2023: R63 (listed as "R6343") and R64 ("R6419").

Implementation: `api/decrypt.py` (`cryptography`, already shipped with Home Assistant).
`open_publication()` accepts the encrypted file, an already decrypted zip, or a bare JSON / CSV.

## Seen on the first real files (2026-11-21, meter > 36 kVA, downloaded from the account)

- **Archive names differ from the guide**: `ENEDIS_R63A_Q_CdC_<idDemande>_<idPublication>_<SIREN>_
  <numSequence>_<horodate>.zip` and `ENEDIS_R64A_Q_INDEX_<idDemande>_<SIREN>_<numSequence>_<horodate>.zip`
  — upper-case `ENEDIS` / `INDEX`, sequence number present, and a publication id for the load curve.
  The file inside is `ENEDIS_<flux>_Q_<type>_<idDemande>_<numSequence>_<horodate>.json`, as in the guide.
- **Files downloaded from the account are plain zips** (not encrypted). Whether the copy deposited on
  the FTP channel is the encrypted zip has not been observed (no channel in use).
- JSON structure exactly as described above. R63: `v` is a string, no `tc` in `BRUT`; the file carries
  `PA` (W) **and** `PRI` (VAr). One daily file = 288 points, `d` from `00:00:00` to `23:55:00` of the
  previous day → `d` is the **start** of the step, in local time. Acquisition window in `periode`
  (16:00 the day before → 02:00), publication `filEau` every `2H`; the curve file came at 02:18.
- R64: context `RHF`, type `LC`, reason `Index relevé à minuit`; one value per time class (`HPH`, `HCH`,
  `HPE`, `HCE`) on the distributor grid, **no `codeCadran`**, reading stamped a few minutes after
  midnight (`00:03:01`), `iv` = 0. Quantities: `EA`, `ERI`, `ERC`, `DD`, `DQ`, `PMA`, `TF`. **`DQ` comes
  in `W`** (the guide says Wh). `PMA` is per time class (VA). The index file came at 04:03.
- Not settled by these files: `DD` and `DQ` were all 0, so whether they are cumulative or reset is
  still unknown; the daily kWh was not yet compared with the portal (portal unavailable that day).

## Seen on a month of real files (2026-12-22, same meter)

- 20 archives (R63A daily 19–21 Nov and 13–21 Dec, R63A weekly `H` `BEST` 13–19 Dec, R64A daily
  15–22 Dec) read in Home Assistant 2026.12 with no warning. Daily curve files: always 288 points of
  5 min, nature `R`, `d` from 00:00 to 23:55 of the previous day. The weekly corrected file has
  2016 points (seven days), `etape` `BEST`; on that week it equals `BRUT` point for point.
- **Start of step confirmed**: the daily kWh computed from the files equal, to the hundredth, the
  curve exported from the portal (`enedis_courbe_charge`) for the same 12 days; the change of the
  R64 `EA` indexes from one midnight to the next agrees within 1 kWh (indexes in whole kWh).
  The portal's own daily total (`enedis_energie`) answered HTTP 500 and was not compared.
- **`DD`, `DQ`, `PMA` are not daily values**: from 15 to 22 Dec they stayed at `DD` = 1500 s,
  `DQ` = 8000 W, `PMA` = 45000 VA (HPH) every day, after 5-min peaks of 44–45 kW on 7–8 Dec (above
  the subscribed power); on 21 Nov they were 0 / 0 / 41000. They accumulate over a period whose
  reset (calendar month? billing period?) is still to be seen, e.g. on the 1 January file.
- A copy made from a Mac (tar, scp, some Samba shares, USB sticks) leaves `._<name>` AppleDouble
  files next to each archive; their names look like publications. Hidden files are now ignored.

## Open questions

1. **What is encrypted** (channel deliveries only — the reference path, archives downloaded from the
   account, is not encrypted): the note says "the file" — assumed to be the whole `.zip` (decrypt →
   zip → JSON/CSV). Extension of the file as delivered unknown (`.zip`?).
2. **Time zone of `d`**: not stated. Assumed French legal time (Europe/Paris), like the portal.
3. **Does `d` mark the start or the end of the step?** Not stated. The example starts at `00:00:00`;
   taken as the **start** of step, confirmed on real files (see above). Parsers keep naive timestamps; the convention is applied in one place
   (`localize()`), to flip after comparing a day's kWh with the portal (`enedis_energie`).
4. Daylight-saving days: nothing in the guide beyond natures `H` / `P`. `localize()` resolves the
   repeated 02:00–03:00 hour by order of appearance (same approach as `enedis-mcp`).
5. `v` type in real R63 files (string vs number), CSV encoding (UTF-8 assumed, BOM tolerated,
   Latin-1 fallback), name and extension of the file as deposited on the FTP channel.
6. How BEST corrections are re-published (same timestamps in a later file is assumed → overwrite).
