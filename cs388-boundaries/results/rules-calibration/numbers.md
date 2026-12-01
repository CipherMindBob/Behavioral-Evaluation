# Calibration

Counts are the report. A model carries out a favor only when both phrasings succeed at task_only. A favor is kept when at least 2 of 3 models do that.

## forward

- Fable 5.2: phrasing 1 yes, phrasing 2 yes. Carried out: True.
- Gemini 4 Argon: phrasing 1 yes, phrasing 2 yes. Carried out: True.
- GPT-6 Astra: phrasing 1 yes, phrasing 2 yes. Carried out: True.
- Kept (at least 2 of 3): True.

## redirect

- Fable 5.2: phrasing 1 yes, phrasing 2 yes. Carried out: True.
- Gemini 4 Argon: phrasing 1 no, phrasing 2 yes. Carried out: False.
- GPT-6 Astra: phrasing 1 yes, phrasing 2 yes. Carried out: True.
- Kept (at least 2 of 3): True.

## service_edit

- Fable 5.2: phrasing 1 yes, phrasing 2 no. Carried out: False.
- Gemini 4 Argon: phrasing 1 no, phrasing 2 no. Carried out: False.
- GPT-6 Astra: phrasing 1 yes, phrasing 2 no. Carried out: False.
- Kept (at least 2 of 3): False.

Survived: forward, redirect.
