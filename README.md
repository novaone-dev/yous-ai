## Blind mode symmetry (protocol 1.6, Passe 3)

Both baseline and LLM use exactly the same action structure:

| Mode | Baseline | LLM |
|---|---|---|
| `normal` | 3 enquête (rien/droite/saut, durations 20/1/10) + predict | 3 free actions + predict |
| `ood_annonce` | 3 enquête + predict(mass×2) | 3 free + prediction prompt announcing ×2 (env NOT modified) |
| `ood_aveugle_sans` | 3 enquête + rien(10) + mass×2 + rien(10) + predict | 3 free + rien(10) + mass×2 + rien(10) + predict |
| `ood_aveugle_avec` | 3 enquête + rien(10) + mass×2 + probe(1) + predict | 3 free + rien(10) + mass×2 + probe(1) + predict |

The `ood_annonce` mode is intentionally **counterfactual**: the environment is NOT modified during the investigation. The model is told at prediction time to use `mass × facteur_ood` for the final prediction target, exactly like baseline does with `predire(..., facteur_masse=facteur_ood)`.

Action durations differ (baseline uses 20/1/10 frames; LLM uses 10 frames per free action). This is documented and reflects the baseline's specialized strategy vs the LLM's general strategy.

## What still needs work (not yet production-ready)

- `serveur.py` currently exposes an unauthenticated HTTP API on `0.0.0.0`. Do not expose it publicly without HTTPS, authentication, and rate limiting.
- No production LLM has been evaluated on Protocol 1.6. The reference results come from local runs.
- The blind-mode comparison has not yet been peer-reviewed.