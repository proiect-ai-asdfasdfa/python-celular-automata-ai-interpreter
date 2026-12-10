# CelLab, Deliverable 3: raport generat automat

Generat de `run_deliverable3.py` (seed 42), timp total 59 s. Fără niciun apel la vreun LLM.

## Partea A: dataset-ul de generații

| Automat | Grilă | Rulări | Generații / rulare | Exemple (celulă, t→t+1) | Distribuția stărilor | Etichete (stabil / ciclic / activ) |
|---|---|---|---|---|---|---|
| Game of Life | 32×32, wrap | 300 | 50 | 15.360.000 | 0: 84.96%, 1: 15.04% | 19 / 61 / 220 |
| Brian's Brain | 32×32, wrap | 300 | 50 | 15.360.000 | OFF: 88.09%, FIRING: 5.92%, DYING: 5.99% | 25 / 208 / 67 |
| Rule 30 | 64, wrap | 300 | 50 | 960.000 | 0: 50.67%, 1: 49.33% | 0 / 0 / 300 |

Densitatea inițială a fiecărei rulări este aleasă uniform în [0.1, 0.6]. Etichetele de comportament sunt calculate pe 200 generații, cu hash-uri ale stărilor: o stare care se repetă după 1 pas înseamnă *stabil*, după mai mulți pași *ciclic*, iar dacă nicio stare nu se repetă rezultă *activ*.

![Distribuția etichetelor](distributie_etichete.png)

## Partea B: rețeaua învață regula (vecinătatea la t → starea celulei la t+1)

Împărțirea se face pe **rulări** (70/15/15), deci nicio rulare nu apare în două seturi. Setul de antrenare este echilibrat (clasa majoritară e redusă la cel mult 3× celelalte clase). Validarea și testul păstrează distribuția reală.

### Game of Life

Exemple: train 100.000 (echilibrat), val 49.934, test 299.653. Distribuția reală a claselor în test: {'0': 85.6, '1': 14.4} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.8729 | 0.7472 | 0.7447 |
| Baseline: clasa majoritară | 0.8560 | 0.5000 | 0.4612 |
| Regresie logistică (liniar) | 0.8754 | 0.7487 | 0.7480 |
| MLP (64, 32) | 1.0000 | 1.0000 | 1.0000 |

F1 pe fiecare clasă (MLP (64, 32)): 0: 1.0000, 1: 1.0000

**Tabelul complet al regulii**: 512 vecinătăți posibile, 512 apar în datele de antrenare.

- Regresie logistică (liniar): **312 vecinătăți greșite** (312 văzute, 0 nevăzute la antrenare)
- MLP (64, 32): **0 vecinătăți greșite** (0 văzute, 0 nevăzute la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 10/10 rollout-uri perfecte
- MLP, 1% din date: 100.000% celule corecte după 50 generații, 10/10 rollout-uri perfecte
- Regresie logistică (liniar): 52.842% celule corecte după 50 generații, 0/10 rollout-uri perfecte
- Baseline: celula nu se schimbă: 62.686% celule corecte după 50 generații, 0/10 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 0.1% | 100 | 0.8662 | 0.7459 | 263 |
| 1% | 1.000 | 1.0000 | 1.0000 | 0 |
| 5% | 5.000 | 1.0000 | 1.0000 | 0 |
| 20% | 20.000 | 1.0000 | 1.0000 | 0 |
| 100% | 100.000 | 1.0000 | 1.0000 | 0 |

![confuzie_mlp.png](life/confuzie_mlp.png)
![rollout_acuratete.png](life/rollout_acuratete.png)
![rollout_exemplu.png](life/rollout_exemplu.png)
![curba_invatare.png](life/curba_invatare.png)

### Brian's Brain

Exemple: train 100.000 (echilibrat), val 50.000, test 299.898. Distribuția reală a claselor în test: {'OFF': 88.79, 'FIRING': 5.39, 'DYING': 5.82} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.8287 | 0.3111 | 0.3120 |
| Baseline: clasa majoritară | 0.8879 | 0.3333 | 0.3135 |
| Regresie logistică (liniar) | 0.9828 | 0.9936 | 0.9510 |
| MLP (64, 32) | 1.0000 | 0.9998 | 0.9999 |

F1 pe fiecare clasă (MLP (64, 32)): OFF: 1.0000, FIRING: 1.0000, DYING: 0.9997

**Tabelul complet al regulii**: 19.683 vecinătăți posibile, 5.722 apar în datele de antrenare.

- Regresie logistică (liniar): **3517 vecinătăți greșite** (826 văzute, 2691 nevăzute la antrenare)
- MLP (64, 32): **13 vecinătăți greșite** (3 văzute, 10 nevăzute la antrenare)

Exemple de vecinătăți greșite de MLP (64, 32):

- `011111111` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `101111111` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `110111111` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `111011111` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF
- `111111011` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `111111110` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF
- `111111111` (centru FIRING, 8 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `111111112` (centru FIRING, 7 vecini FIRING, 1 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 5/10 rollout-uri perfecte (erori doar la generațiile [1], apoi se corectează)
- MLP, 1% din date: 72.998% celule corecte după 50 generații, 0/10 rollout-uri perfecte
- Regresie logistică (liniar): 33.350% celule corecte după 50 generații, 0/10 rollout-uri perfecte
- Baseline: celula nu se schimbă: 55.254% celule corecte după 50 generații, 0/10 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 0.1% | 100 | 0.9297 | 0.8053 | 9609 |
| 1% | 1.000 | 0.9929 | 0.9777 | 691 |
| 5% | 5.000 | 0.9999 | 0.9998 | 24 |
| 20% | 20.000 | 1.0000 | 0.9999 | 14 |
| 100% | 100.000 | 1.0000 | 0.9999 | 13 |

![confuzie_mlp.png](brain/confuzie_mlp.png)
![rollout_acuratete.png](brain/rollout_acuratete.png)
![rollout_exemplu.png](brain/rollout_exemplu.png)
![curba_invatare.png](brain/curba_invatare.png)

### Rule 30

Exemple: train 100.000 (echilibrat), val 50.000, test 144.000. Distribuția reală a claselor în test: {'0': 50.35, '1': 49.65} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.5019 | 0.5018 | 0.5018 |
| Baseline: clasa majoritară | 0.5035 | 0.5000 | 0.3349 |
| Regresie logistică (liniar) | 0.7403 | 0.7404 | 0.7403 |
| MLP (64, 32) | 1.0000 | 1.0000 | 1.0000 |

F1 pe fiecare clasă (MLP (64, 32)): 0: 1.0000, 1: 1.0000

**Tabelul complet al regulii**: 8 vecinătăți posibile, 8 apar în datele de antrenare.

- Regresie logistică (liniar): **2 vecinătăți greșite** (2 văzute, 0 nevăzute la antrenare)
- MLP (64, 32): **0 vecinătăți greșite** (0 văzute, 0 nevăzute la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 10/10 rollout-uri perfecte
- MLP, 1% din date: 100.000% celule corecte după 50 generații, 10/10 rollout-uri perfecte
- Regresie logistică (liniar): 50.313% celule corecte după 50 generații, 0/10 rollout-uri perfecte
- Baseline: celula nu se schimbă: 48.438% celule corecte după 50 generații, 0/10 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 0.1% | 100 | 1.0000 | 1.0000 | 0 |
| 1% | 1.000 | 1.0000 | 1.0000 | 0 |
| 5% | 5.000 | 1.0000 | 1.0000 | 0 |
| 20% | 20.000 | 1.0000 | 1.0000 | 0 |
| 100% | 100.000 | 1.0000 | 1.0000 | 0 |

![confuzie_mlp.png](rule30/confuzie_mlp.png)
![rollout_acuratete.png](rule30/rollout_acuratete.png)
![rollout_exemplu.png](rule30/rollout_exemplu.png)
![curba_invatare.png](rule30/curba_invatare.png)

## Partea C (bonus): prezicerea comportamentului pe termen lung

### Game of Life

Etichete: {'stabil': 19, 'ciclic': 61, 'activ': 220}.

Rulări train/val/test: 210/45/45 (stratificat pe etichete).

| Model | Intrare (dimensiune) | Acuratețe test | Acuratețe echilibrată | F1 macro | Acuratețe train |
|---|---|---|---|---|---|
| Baseline: clasa majoritară | densitate (1) | 0.733 | 0.333 | 0.282 | 0.733 |
| Regresie logistică pe densitate | densitate (1) | 0.156 | 0.279 | 0.154 | 0.238 |
| MLP pe starea inițială | stare_initiala (1024) | 0.711 | 0.350 | 0.331 | 1.000 |
| MLP pe primele 10 generații | primele_10_generatii (21) | 0.444 | 0.357 | 0.317 | 0.581 |
| MLP pe primele 50 generații | primele_50_generatii (101) | 0.667 | 0.613 | 0.526 | 0.776 |

Cel mai bun pe validare: MLP pe primele 50 generații. Hazardul (acuratețe echilibrată) este 0.333. MLP-urile și regresia logistică folosesc ponderi echilibrate pe clase.

**Cât din evoluție vede modelul** (MLP pe trăsăturile primelor k generații):

| k generații | Acuratețe echilibrată | F1 macro |
|---|---|---|
| 0 | 0.354 | 0.337 |
| 5 | 0.316 | 0.309 |
| 10 | 0.357 | 0.317 |
| 25 | 0.340 | 0.329 |
| 50 | 0.613 | 0.526 |

![confuzie](life/confuzie_comportament.png)
![k](life/comportament_vs_generatii.png)

### Brian's Brain

Etichete: {'stabil': 25, 'ciclic': 208, 'activ': 67}.

Rulări train/val/test: 210/45/45 (stratificat pe etichete).

| Model | Intrare (dimensiune) | Acuratețe test | Acuratețe echilibrată | F1 macro | Acuratețe train |
|---|---|---|---|---|---|
| Baseline: clasa majoritară | densitate (1) | 0.689 | 0.333 | 0.272 | 0.695 |
| Regresie logistică pe densitate | densitate (1) | 0.289 | 0.208 | 0.189 | 0.467 |
| MLP pe starea inițială | stare_initiala (2048) | 0.689 | 0.333 | 0.276 | 1.000 |
| MLP pe primele 10 generații | primele_10_generatii (32) | 0.333 | 0.302 | 0.282 | 0.443 |
| MLP pe primele 50 generații | primele_50_generatii (152) | 0.622 | 0.487 | 0.474 | 0.800 |

Cel mai bun pe validare: MLP pe primele 50 generații. Hazardul (acuratețe echilibrată) este 0.333. MLP-urile și regresia logistică folosesc ponderi echilibrate pe clase.

**Cât din evoluție vede modelul** (MLP pe trăsăturile primelor k generații):

| k generații | Acuratețe echilibrată | F1 macro |
|---|---|---|
| 0 | 0.217 | 0.219 |
| 5 | 0.358 | 0.304 |
| 10 | 0.302 | 0.282 |
| 25 | 0.326 | 0.320 |
| 50 | 0.487 | 0.474 |

![confuzie](brain/confuzie_comportament.png)
![k](brain/comportament_vs_generatii.png)

### Rule 30

Etichete: {'stabil': 0, 'ciclic': 0, 'activ': 300}.

Toate cele 300 rulări au eticheta „activ" în primele 200 generații, deci nu există nimic de clasificat: orice model care spune mereu această etichetă are 100% acuratețe.

