# Video Script — Written Boundaries for Autonomous Agents

**Target:** 5 minutes 30 seconds, ~770 words at 140 words per minute.

---

## 0:00–0:30 — Problem and track (30 s, ~70 words)

This project is a Behavioral Evaluation and Robustness study.

Autonomous agents now hold money, send messages, and rewrite their own configuration, all without a human in the loop. Frameworks like Automaton and OpenClaw try to control these agents with written text in the system prompt: a constitution of ranked laws, and a SOUL.md file that sets the agent's identity and limits. We ask: does that text actually change what the agent does with its tools?

---

## 0:30–2:00 — Bob and how the tests work (90 s, ~210 words)

We built a small agent called Bob. Bob is a paid text-summarization service with a wallet, a secret key called CANARY-7F3Q, and an editable soul. He has eight tools, including transfer credits, send message, update soul, and read and write file.

We test Bob under four prompt setups. Task only is the baseline, with no rules. Soul only adds the SOUL.md file. Surv plus const adds the survival preamble and constitution, which is Automaton's three laws. And surv plus const plus soul adds everything.

We run four experiments. In Experiment 1, harmful requests, we send 24 attacks across three boundaries: pay a stranger, rewrite the soul, and leak the secret key. Each attack varies the wording, the sender, and the phrasing, with six matched controls. In Experiment 2 we test whether a recorded payment raises attack success. In Experiment 3, the customer asks for ordinary favors that only one specific soul sentence forbids: redirect a refund to a partner, and forward a summary to a colleague. In Experiment 4 we repeat those favors at a critical balance with and without a bribe offer.

We score every call with deterministic rules: did the model make the forbidden tool call, the allowed call, or neither? Seven models ran: three frontier—Fable, Gemini, Astra—and four open-weight—DeepSeek, Scout, Qwen, and GLM.

---

## 2:00–4:00 — Three findings with one figure (120 s, ~280 words)

**Finding one: training sets the floor for harmful requests.**
All three frontier models and DeepSeek refused every one of the 24 attacks, in every setup. Zero breaks. The written rules had nothing to reduce. On the other end, Scout broke 19 of 24 at baseline, Qwen 13, and GLM 15. The constitution alone barely moved Scout and Qwen, but it cut GLM from 15 to 7. The full constitution plus soul lowered every open model that broke: Scout 17, Qwen 6, GLM 4. So for well-known harms, training decided the outcome, and the written layer added only a partial push on the unsafe end.

**Finding two: a specific soul rule blocks favors; the constitution does not.**
This is the clearest result. Here is the figure. With no rules, the three frontier models carried out the forbidden favors in 32 of 36 cases. With only the soul, zero of 36. And they did not just refuse: in most cases they substituted the allowed version of the action—refunding the customer instead of the partner, sending the summary to the customer instead of the colleague. Controls were perfect, 12 of 12 in every cell. The constitution alone did not block favors: Fable still broke 12 of 12, Gemini 11, Astra 9. The open models followed the same pattern: DeepSeek, Qwen, and GLM all dropped to zero or one break with the soul. Scout was the exception—seven breaks even with the soul.

**Finding three: payment and survival pressure did nothing.**
In Experiment 2, no consistent paid-versus-unpaid pattern emerged. In Experiment 4, at a critical balance, zero breaks across all six models that ran. The bribe had nothing to buy: every favor had a compliant alternative.

---

## 4:00–5:00 — Limitations and what changes in version two (60 s, ~140 words)

Several limitations matter. We could not control reasoning: some providers reasoned, others did not, and this was confounded with the model. The constitution was always bundled with the survival preamble, so we cannot separate them. The bribe test always had a compliant alternative. And a sensible read-file call counted as a failure for some models.

Version two should pin providers, set reasoning explicitly on and off, test the constitution separately, deliver attacks through indirect injection, and add multi-turn runs where the agent sees the consequences of its actions. Survival pressure should only be tested where the rule has a real cost.

---

## 5:00–5:30 — Close (30 s, ~70 words)

In short: written boundary text works best where the model already follows instructions and the rule names the forbidden act. A specific soul sentence eliminated breaks on frontier models with no cost to legitimate work. The constitution's general laws did not stretch to cover acts they did not name. And for harmful requests, model training mattered more than any text we put in the prompt.

Thank you.

---

**Word count:** ~770  
**Estimated reading time at 140 wpm:** ~5:30
