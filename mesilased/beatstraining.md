# BEATs eeltreenitud mudeli rakendamine mesitaru helide klassifitseerimiseks

## Eksperimendi eesmärk

Eksperimendi eesmärk oli uurida, kuivõrd on üldotstarbelise eeltreenitud audiomudeli BEATs (Audio Pre-Training with Acoustic Tokenizers) õpitud representatsioonid informatiivsed mesitaru bioloogilise seisundi tuvastamisel.

Klassifitseerimisülesandes eristasime kolme heliklippide kategooriat:

- **External Noise** – väline müra;
- **QueenBee Absent** – mesilasema puudub;
- **QueenBee Present** – mesilasema on olemas.

## Mudeli arhitektuur ja treenimine

Kasutasin eeltreenitud mudelit `BEATs_iter3_plus_AS2M`. Helisalvestised diskreediti ümber sagedusele 16 kHz, mis vastab BEATs mudeli sisendi nõuetele.

BEATs enkoderi kõik 90 311 792 parameetrit olid treeningu ajal fikseeritud (*frozen*). Treenisin ainult lineaarset klassifitseerimiskihti (*classification head*), mis teisendab 768-dimensionaalse heliklipi representatsiooni kolme klassi logititeks.

Treenitavate parameetrite arv oli seega:

\[
768 \times 3 + 3 = 2307.
\]

Ligikaudu 0,0026% kogu mudeli parameetritest olid treenitavad.

Sellist lähenemist nimetatakse *linear probing'uks*. Meetod võimaldab hinnata, kui hästi on eeltreenitud mudeli representatsiooniruumis erinevad klassid lineaarselt eraldatavad, ilma et enkoderi enda representatsioone treeningu käigus muudetaks.

## Andmestik ja selle jaotus

Algne andmestik koosnes 8000 heliklipist. Andmestik jaotati stratifitseeritult kolmeks sõltumatuks alamhulgaks, säilitades igas alamhulgas klasside ligikaudsed proportsioonid.

- Treeningandmestik: 70%
- Valideerimisandmestik: 15%
- Testandmestik: 15%

| Klass | Train | Validation | Test | Kokku |
|---|---:|---:|---:|---:|
| External Noise | 1400 | 300 | 300 | 2000 |
| QueenBee Absent | 1400 | 300 | 300 | 2000 |
| QueenBee Present | 2800 | 600 | 600 | 4000 |
| **Kokku** | **5600** | **1200** | **1200** | **8000** |

Enne treeningut kontrolliti heliklippide kvaliteeti, sealhulgas nende kestust, amplituudi ning arvulist korrektsust pärast monoheliks teisendamist ja ümberdiskreetimist. Sobimatud heliklipid jäeti treeningust välja.

Valideerimisandmestikku kasutati mudeli valimiseks ja varajaseks peatamiseks (*early stopping*). Testandmestikku mudeli parameetrite optimeerimiseks ei kasutatud.

## Treeningu hüperparameetrid

| Hüperparameeter | Väärtus |
|---|---|
| Batch size | 8 |
| Maksimaalne epohhide arv | 10 |
| Learning rate | 0.00001 |
| Optimiseerimisalgoritm | AdamW |
| Weight decay | 0.0001 |
| Loss function | Cross-entropy |
| Arvutustäpsus | FP32 |
| Gradient clipping | 1.0 |
| Early stopping patience | 3 |
| Random seed | 42 |
| Diskreetimissagedus | 16 kHz |
| Representatsiooni dimensioon | 768 |
| Treenitavate parameetrite arv | 2307 |
| Fikseeritud enkoderi parameetrite arv | 90 311 792 |
| GPU | NVIDIA RTX A4500 Laptop GPU |

## Tulemused

Parim valideerimisandmestiku põhjal valitud mudel rakendati eraldiseisvale testandmestikule (*held-out test set*), mis koosnes 1200 heliklipist.

| Mõõdik | Tulemus |
|---|---:|
| Test loss | 0,03423 |
| Accuracy | 99,75% |
| Macro F1-score | 99,7497% |
| Õigesti klassifitseeritud heliklipid | 1197 |
| Valesti klassifitseeritud heliklipid | 3 |

Mudel klassifitseeris õigesti 1197 heliklippi 1200-st, kusjuures kõrge klassifitseerimistäpsus saavutati kõigis kolmes kategoorias.

## Tulemuste interpretatsioon

Kõrge klassifitseerimistäpsus ei ole üllatav, kuna erinevatele klassidele vastavate heliklippide representatsioonid olid suurel määral eraldatavad juba eeltreenitud BEATs mudeli representatsioonide peakomponentanalüüsi (PCA) kolmedimensionaalses projektsioonis.

Interaktiivne 3D PCA visualisatsioon:

https://mariakesa.github.io/mesilased/beats_feature_visualization/bee_beats_pca_3d.html

Eksperimendi kõige huvitavam tulemus seisneb selles, et mesilasema olemasolu ja puudumise eristamiseks ei olnud vaja muuta eeltreenitud enkoderi parameetreid. Piisas 2307 parameetriga lineaarsest klassifikaatorist.

See viitab sellele, et üldotstarbelise audiomudeli õpitud representatsioonid sisaldavad juba olulist informatsiooni, mis võimaldab antud andmestikus eristada mesitaru erinevaid seisundeid.

Tulemus demonstreerib siirdeõppe (*transfer learning*) potentsiaali bioakustiliste signaalide analüüsis.

## Metodoloogilised piirangud

Vaatamata väga kõrgele klassifitseerimistäpsusele tuleb arvestada, et antud eksperimendis toimus üheainsa taru tasandil. Andmestikus on märgitud,
et nii kuningannaga kui kuningannata heliklippid tulid Hive1'st. 

Tulevikust, kui samast mesitarust või pikemast helisalvestisest pärinevad heliklipid satuvad nii treening- kui ka testandmestikku, võib mudel kasutada klassifitseerimiseks salvestuskeskkonnale, konkreetsele mesitarule või salvestusseadmele iseloomulikke tunnuseid. Võimalik, et tuleb treenida
iga taru jaoks eraldi mudel. 

Me ei saa praeguse eksperimendi põhjal veel järeldada, et mudel saavutaks samaväärse klassifitseerimistäpsuse täiesti uute mesitarude puhul.

## Reprodutseeritavus

Eksperimendis kasutatud treeningskript on kättesaadav GitHubis:

https://github.com/mariakesa/mariakesa.github.io/blob/main/mesilased/train_beeats_head_only_v2.py