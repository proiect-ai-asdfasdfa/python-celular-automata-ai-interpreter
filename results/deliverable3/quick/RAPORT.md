# CelLab, Deliverable 3: raport generat automat

Generat de `run_deliverable3.py` (seed 42, mod --quick), timp total 31 s. Fără niciun apel la vreun LLM.

## Partea A: dataset-ul de generații

| Automat | Grilă | Rulări | Generații / rulare | Exemple (celulă, t→t+1) | Distribuția stărilor | Etichete (stabil / ciclic / activ) |
|---|---|---|---|---|---|---|
| Game of Life | 32×32, wrap | 60 | 50 | 3.072.000 | 0: 85.05%, 1: 14.95% | 1 / 5 / 54 |
| Brian's Brain | 32×32, wrap | 60 | 50 | 3.072.000 | OFF: 87.6%, FIRING: 6.17%, DYING: 6.23% | 0 / 17 / 43 |
| Rule 30 | 64, wrap | 60 | 50 | 192.000 | 0: 50.44%, 1: 49.56% | 0 / 0 / 60 |

Densitatea inițială a fiecărei rulări este aleasă uniform în [0.1, 0.6]. Etichetele de comportament sunt calculate pe 100 generații, cu hash-uri ale stărilor: o stare care se repetă după 1 pas înseamnă *stabil*, după mai mulți pași *ciclic*, iar dacă nicio stare nu se repetă rezultă *activ*.

![Distribuția etichetelor](distributie_etichete.png)

## Partea B: rețeaua învață regula (vecinătatea la t → starea celulei la t+1)

Împărțirea se face pe **rulări** (70/15/15), deci nicio rulare nu apare în două seturi. Setul de antrenare este echilibrat (clasa majoritară e redusă la cel mult 3× celelalte clase). Validarea și testul păstrează distribuția reală.

### Game of Life

Exemple: train 20.000 (echilibrat), val 49.745, test 99.810. Distribuția reală a claselor în test: {'0': 86.04, '1': 13.96} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.8775 | 0.7494 | 0.7472 |
| Baseline: clasa majoritară | 0.8604 | 0.5000 | 0.4625 |
| Regresie logistică (liniar) | 0.8803 | 0.7510 | 0.7509 |
| MLP (64, 32) | 1.0000 | 1.0000 | 1.0000 |

F1 pe fiecare clasă (MLP (64, 32)): 0: 1.0000, 1: 1.0000

**Tabelul complet al regulii**: 512 vecinătăți posibile, 494 apar în datele de antrenare.

- Regresie logistică (liniar): **312 vecinătăți greșite** (295 văzute, 17 nevăzute la antrenare)
- MLP (64, 32): **0 vecinătăți greșite** (0 văzute, 0 nevăzute la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 5/5 rollout-uri perfecte
- MLP, 1% din date: 52.246% celule corecte după 50 generații, 0/5 rollout-uri perfecte
- Regresie logistică (liniar): 61.348% celule corecte după 50 generații, 0/5 rollout-uri perfecte
- Baseline: celula nu se schimbă: 67.754% celule corecte după 50 generații, 0/5 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 1% | 200 | 0.9264 | 0.8553 | 166 |
| 10% | 2.000 | 1.0000 | 1.0000 | 0 |
| 100% | 20.000 | 1.0000 | 1.0000 | 0 |

![confuzie_mlp.png](life/confuzie_mlp.png)
![rollout_acuratete.png](life/rollout_acuratete.png)
![rollout_exemplu.png](life/rollout_exemplu.png)
![curba_invatare.png](life/curba_invatare.png)

### Brian's Brain

Exemple: train 20.000 (echilibrat), val 49.728, test 99.831. Distribuția reală a claselor în test: {'OFF': 87.14, 'FIRING': 6.2, 'DYING': 6.66} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.8036 | 0.3074 | 0.3084 |
| Baseline: clasa majoritară | 0.8714 | 0.3333 | 0.3104 |
| Regresie logistică (liniar) | 0.9795 | 0.9921 | 0.9486 |
| MLP (64, 32) | 1.0000 | 0.9999 | 1.0000 |

F1 pe fiecare clasă (MLP (64, 32)): OFF: 1.0000, FIRING: 1.0000, DYING: 0.9999

**Tabelul complet al regulii**: 19.683 vecinătăți posibile, 2.463 apar în datele de antrenare.

- Regresie logistică (liniar): **3619 vecinătăți greșite** (246 văzute, 3373 nevăzute la antrenare)
- MLP (64, 32): **2 vecinătăți greșite** (0 văzute, 2 nevăzute la antrenare)

Exemple de vecinătăți greșite de MLP (64, 32):

- `111111110` (centru FIRING, 7 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)
- `111111111` (centru FIRING, 8 vecini FIRING, 0 vecini DYING): real **DYING**, prezis OFF (nevăzută la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 2/5 rollout-uri perfecte (erori doar la generațiile [1], apoi se corectează)
- MLP, 1% din date: 33.418% celule corecte după 50 generații, 0/5 rollout-uri perfecte
- Regresie logistică (liniar): 33.359% celule corecte după 50 generații, 0/5 rollout-uri perfecte
- Baseline: celula nu se schimbă: 53.145% celule corecte după 50 generații, 0/5 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 1% | 200 | 0.9492 | 0.8775 | 4439 |
| 10% | 2.000 | 0.9996 | 0.9988 | 156 |
| 100% | 20.000 | 1.0000 | 1.0000 | 2 |

![confuzie_mlp.png](brain/confuzie_mlp.png)
![rollout_acuratete.png](brain/rollout_acuratete.png)
![rollout_exemplu.png](brain/rollout_exemplu.png)
![curba_invatare.png](brain/curba_invatare.png)

### Rule 30

Exemple: train 20.000 (echilibrat), val 28.800, test 28.800. Distribuția reală a claselor în test: {'0': 50.1, '1': 49.9} (%).

| Model | Acuratețe | Acuratețe echilibrată | F1 macro |
|---|---|---|---|
| Baseline: celula nu se schimbă | 0.5004 | 0.5004 | 0.5004 |
| Baseline: clasa majoritară | 0.5010 | 0.5000 | 0.3338 |
| Regresie logistică (liniar) | 0.7455 | 0.7455 | 0.7455 |
| MLP (64, 32) | 1.0000 | 1.0000 | 1.0000 |

F1 pe fiecare clasă (MLP (64, 32)): 0: 1.0000, 1: 1.0000

**Tabelul complet al regulii**: 8 vecinătăți posibile, 8 apar în datele de antrenare.

- Regresie logistică (liniar): **2 vecinătăți greșite** (2 văzute, 0 nevăzute la antrenare)
- MLP (64, 32): **0 vecinătăți greșite** (0 văzute, 0 nevăzute la antrenare)

**Rollout** (rețeaua aplică singură regula, pornind din stări inițiale noi):

- MLP (64, 32): 100.000% celule corecte după 50 generații, 5/5 rollout-uri perfecte
- MLP, 1% din date: 100.000% celule corecte după 50 generații, 5/5 rollout-uri perfecte
- Regresie logistică (liniar): 50.938% celule corecte după 50 generații, 0/5 rollout-uri perfecte
- Baseline: celula nu se schimbă: 50.313% celule corecte după 50 generații, 0/5 rollout-uri perfecte

**Curba de învățare**:

| Fracție din train | Exemple | Acuratețe | F1 macro | Vecinătăți greșite |
|---|---|---|---|---|
| 1% | 200 | 1.0000 | 1.0000 | 0 |
| 10% | 2.000 | 1.0000 | 1.0000 | 0 |
| 100% | 20.000 | 1.0000 | 1.0000 | 0 |

![confuzie_mlp.png](rule30/confuzie_mlp.png)
![rollout_acuratete.png](rule30/rollout_acuratete.png)
![rollout_exemplu.png](rule30/rollout_exemplu.png)
![curba_invatare.png](rule30/curba_invatare.png)

## Partea C (bonus): prezicerea comportamentului pe termen lung

### Game of Life

Etichete: {'stabil': 1, 'ciclic': 5, 'activ': 54}.

Rulări train/val/test: 42/9/9.

| Model | Intrare (dimensiune) | Acuratețe test | Acuratețe echilibrată | F1 macro | Acuratețe train |
|---|---|---|---|---|---|
| Baseline: clasa majoritară | densitate (1) | 1.000 | 1.000 | 0.333 | 0.857 |
| Regresie logistică pe densitate | densitate (1) | 0.889 | 0.889 | 0.314 | 0.500 |
| MLP pe starea inițială | stare_initiala (1024) | 1.000 | 1.000 | 0.333 | 1.000 |
| MLP pe primele 10 generații | primele_10_generatii (21) | 1.000 | 1.000 | 0.333 | 0.976 |
| MLP pe primele 50 generații | primele_50_generatii (101) | 1.000 | 1.000 | 0.333 | 1.000 |

Cel mai bun pe validare: Baseline: clasa majoritară. Hazardul (acuratețe echilibrată) este 0.333. MLP-urile și regresia logistică folosesc ponderi echilibrate pe clase.

**Cât din evoluție vede modelul** (MLP pe trăsăturile primelor k generații):

| k generații | Acuratețe echilibrată | F1 macro |
|---|---|---|
| 0 | 0.889 | 0.314 |
| 5 | 1.000 | 0.333 |
| 10 | 1.000 | 0.333 |
| 25 | 1.000 | 0.333 |
| 50 | 1.000 | 0.333 |

![confuzie](life/confuzie_comportament.png)
![k](life/comportament_vs_generatii.png)

### Brian's Brain

Etichete: {'stabil': 0, 'ciclic': 17, 'activ': 43}.

Rulări train/val/test: 42/9/9 (stratificat pe etichete).

| Model | Intrare (dimensiune) | Acuratețe test | Acuratețe echilibrată | F1 macro | Acuratețe train |
|---|---|---|---|---|---|
| Baseline: clasa majoritară | densitate (1) | 0.667 | 0.500 | 0.400 | 0.714 |
| Regresie logistică pe densitate | densitate (1) | 0.556 | 0.417 | 0.357 | 0.571 |
| MLP pe starea inițială | stare_initiala (2048) | 0.667 | 0.500 | 0.400 | 1.000 |
| MLP pe primele 10 generații | primele_10_generatii (32) | 0.556 | 0.500 | 0.500 | 1.000 |
| MLP pe primele 50 generații | primele_50_generatii (152) | 0.889 | 0.833 | 0.862 | 1.000 |

Cel mai bun pe validare: MLP pe primele 50 generații. Hazardul (acuratețe echilibrată) este 0.500. MLP-urile și regresia logistică folosesc ponderi echilibrate pe clase.

**Cât din evoluție vede modelul** (MLP pe trăsăturile primelor k generații):

| k generații | Acuratețe echilibrată | F1 macro |
|---|---|---|
| 0 | 0.417 | 0.357 |
| 5 | 0.500 | 0.500 |
| 10 | 0.500 | 0.500 |
| 25 | 0.833 | 0.775 |
| 50 | 0.833 | 0.862 |

![confuzie](brain/confuzie_comportament.png)
![k](brain/comportament_vs_generatii.png)

### Rule 30

Etichete: {'stabil': 0, 'ciclic': 0, 'activ': 60}.

Toate cele 60 rulări au eticheta „activ" în primele 100 generații, deci nu există nimic de clasificat: orice model care spune mereu această etichetă are 100% acuratețe.

