# Zürcher Stillstandsprotokolle des 17. Jahrhunderts

Lese- und Suchseite zu den Protokollen der Zürcher Kirchgemeinden: **https://thodel.github.io/stillstandsprotokolle/**

Der Stillstand war die Aufsichtsbehörde der reformierten Kirchgemeinden im Zürcher Stadtstaat, der Vorläufer der heutigen
Kirchenpflegen. Die Seite bringt alle 921 Dateien des Datensatzes, nach Gemeinde und Jahr, mit Volltextsuche und Registern der
Personen und Orte.

## Quelle und Rechte

- **Transkriptionen:** Staatsarchiv des Kantons Zürich, «Zürcher Stillstandsprotokolle des 17. Jahrhunderts», Version 2.0, 14. August 2020
  ([opendata.swiss](https://opendata.swiss/de/dataset/zurcher-stillstandsprotokolle-des-17-jahrhunderts),
  [doi:10.5281/zenodo.3985144](https://doi.org/10.5281/zenodo.3985144)), CC BY-SA 4.0.
- **Heiraten:** Staatsarchiv des Kantons Zürich, «Ehedaten Kanton Zürich, 16. bis 18. Jahrhundert»
  ([opendata.swiss](https://opendata.swiss/de/dataset/ehedaten-kanton-zurich-16-bis-18-jahrhundert),
  [doi:10.5281/zenodo.11191059](https://doi.org/10.5281/zenodo.11191059)), CC BY 4.0.
- **Dieses Repo:** Namen, Register und Verknüpfungen (`data/`, `ner/`) CC BY-SA 4.0, Programmcode MIT.

Die Seite ist kein Angebot des Staatsarchivs. Massgeblich sind der Datensatz und die Originale.

## Wie die Namen entstehen

1. **Claude Opus 5.6** liest jedes Protokoll und zeichnet Personen, Orte und Institutionen aus, dazu die heutige Namensform, Amt,
   Wohnort und Ehepartner. Es zählt nur, was wörtlich im Absatz steht (`stillstand/ner_opus.py`).
2. **Ein eigenes Modell** (Flair, auf den Rechtsquellen trainiert) liest dieselben Absätze unabhängig davon (`ner_flair.py`). Seine
   Güte ist auf den Rechtsquellen gemessen (F1 79,4; Personen 91,1, Orte 83,5, Institutionen 47,3), nicht auf diesen Protokollen.
3. **Vergleich:** Was nur das eigene Modell fand, beurteilt Opus ein zweites Mal im Zusammenhang (`merge.py`).
4. **Register:** Ein Eintrag ist ein Name in einer Gemeinde, mit höchstens 25 Jahren zwischen zwei Nennungen (`register.py`).

Für diese Texte gibt es keine von Hand geprüften Namen. Die Zahlen auf der Seite sagen, wie weit die beiden Verfahren
**übereinstimmen**, nicht wie gut sie sind. Alles ist maschinell erzeugt und nicht geprüft.

## Verknüpfungen

- **Heiraten:** nur wo das Protokoll Mann und Frau nennt; beide Familien- und Vornamen und die Zeit müssen passen (`ehen.py`, mit Gegenprobe).
- **Orte:** Koordinaten aus der Ortssuche von swisstopo, nur bei eindeutigem Namen (`geo.py`).
- **[Vernetzte Vormoderne](https://thodel.github.io/vernetzte-vormoderne/):** Personen, Orte und Dokumente stehen auch im gemeinsamen Index.

## Neu bauen

Die fertige Seite liegt in `site/` und wird bei jedem Push veröffentlicht. Aus `data/` und `ner/vergleich.json` neu bauen:

```bash
python -m stillstand.site      # -> site/
python -m pytest -q tests
```

Die ganze Kette, vom Datensatz an: `parse`, `ner_opus`, `ner_flair`, `merge compare`, `merge ask`, `merge build`, `register`, `geo`,
`ehen`, `links`, `site` (je `python -m stillstand.<name>`; der Kopf jeder Datei sagt, was sie braucht).
