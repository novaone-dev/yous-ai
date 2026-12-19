# Yous AI — Protocol 1.6 Methodology

## 1. Purpose

This document describes the evaluation conditions used to compare the reference baseline and LLM agents under Protocol 1.6.

The benchmark focuses on physical adaptation: the ability of an agent to respond to changes in physical system parameters during a task.

The objective is to make the evaluation conditions explicit and support reproducible interpretation of reported results.

## 2. Evaluation structure

Both the baseline and LLM evaluation procedures follow the same overall sequence:

1. Initial investigation.
2. Physical intervention where applicable.
3. Additional action or probing phase where applicable.
4. Final prediction.

The baseline and LLM do not use identical exploration policies or identical action durations. These differences are documented below and should be considered when interpreting comparisons.

## 3. Blind-mode comparison

The following table summarizes the action sequence for each evaluation mode.

| Mode | Baseline | LLM |
|---|---|---|
| `normal` | Three predefined investigation actions (`rien`, `droite`, `saut`), with durations of 20, 1, and 10 frames, followed by prediction. | Three free actions, followed by prediction. |
| `ood_annonce` | Three predefined investigation actions, followed by prediction using `facteur_masse = facteur_ood`. | Three free actions, followed by a prediction prompt announcing the ×2.0 mass factor. The environment is not modified during investigation. |
| `ood_aveugle_sans` | Three predefined investigation actions, then `rien(10)`, mass change ×2.0, `rien(10)`, and prediction. | Three free actions, then `rien(10)`, mass change ×2.0, `rien(10)`, and prediction. |
| `ood_aveugle_avec` | Three predefined investigation actions, then `rien(10)`, mass change ×2.0, `probe(1)`, and prediction. | Three free actions, then `rien(10)`, mass change ×2.0, `probe(1)`, and prediction. |

## 4. Interpretation of exploration symmetry

The baseline and LLM procedures share the same high-level investigation and prediction structure.

However, their exploration strategies differ:

- The baseline uses three predefined investigation actions.
- The LLM can select three free actions.
- The baseline action durations are 20, 1, and 10 frames.
- Each LLM free action uses 10 frames.

Consequently, the procedures should not be described as having identical exploration policies or identical action durations.

The shared structure provides a common evaluation sequence, while the documented differences reflect the distinct strategies used by the baseline and LLM agents.

These differences should be disclosed in technical reports and considered in comparative analysis.

## 5. Counterfactual announced mode

The `ood_annonce` mode is intentionally counterfactual.

The physical environment is not modified during the investigation phase.

Instead, the final prediction instruction informs the agent that the mass should be treated as having changed by the OOD factor.

The baseline applies the corresponding factor through:

```python
predire(..., facteur_masse=facteur_ood)