"""
Deliverable 3: dataset de generații + experimente cu rețele neuronale (MLP).

Module:
    dataset.py     Partea A: generează rulări cu simulatorul existent, le salvează (.npz + JSON), etichetează comportamentul.
    features.py    transformă perechile (generația t, generația t+1) în exemple (vecinătate -> starea următoare).
    train.py       Partea B: rețeaua învață regula (baseline-uri, MLP, rollout, tabel complet, curba de învățare).
    behavior.py    Partea C: prezicerea comportamentului pe termen lung (stabil / ciclic / activ).
    plots.py       graficele (matplotlib).

Totul se rulează cu:  python run_deliverable3.py   (sau  --quick  pentru o variantă de ~1 minut).
Codul nu face niciun apel la vreun LLM / serviciu extern; totul e reproductibil (seed fix).
"""
