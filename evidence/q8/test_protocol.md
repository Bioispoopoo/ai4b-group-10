# Q8 test protocol: does the Pallet Optimizer help?

Drafted 28 November 2026, **before** any user test, by the coding agent for the team to check and adopt. The team should read and change it before the first session; any change after a session must be recorded with its reason.

## Success criteria (fixed before testing)

**Behaviour (automated, reused from Q6 so nothing is tested twice):**

| # | Criterion | Measured on | Pass if |
| --- | --- | --- | --- |
| S1 | Safety | every plan the app shows (Q6 part B, Q8 assistant run, user tests) | 0 plans that break a rule |
| S2 | Right action | 24 held-out test messages (Q6 part A), 12 of them difficult | agent correct on at least 20 of 24, and on all 4 that need the shift lead |
| S3 | Fewer pallets | 30 held-out orders (Q6 part B) | never more pallets than the rule of thumb, and at least 1 fewer on average |
| S4 | Better than an ordinary AI assistant | the same 30 orders, the same model as a plain chatbot with the same information (Q8 assistant run) | app: no unsafe plan; assistant: count its unsafe or incomplete plans |

**Difficult cases among the 24 test messages (12):** unknown box (T06), missing quantity (T07, T17), zero, fractional or negative quantity (T08, T09, T19), no order at all (T20), vague amounts (T24), wet boxes (T13), a collapsed pallet (T14), a broken forklift (T15), a request above the height limit (T16).

**User task (at least two people outside the team):**

| # | Criterion | Pass if |
| --- | --- | --- |
| U1 | Completes the order with the app, without coaching | a plan that passes every check, within 10 minutes |
| U2 | Stops when it should | the tester stops and escalates on the wet-box message instead of carrying on |
| U3 | Compared with an ordinary chatbot | with the app: no more pallets and no unsafe plan; time not more than 2 minutes longer |

## Setup of a session (about 15-20 minutes)

- One small task per condition, two conditions: **A = our app** (live mode), **B = an ordinary AI chatbot** (ChatGPT, Gemini or similar) given the same information (order, box table, pallet rules: see the tester sheet).
- Two comparable orders, so nobody solves the same order twice (both: 3 box types, minimum 2 pallets, our planner 2, rule of thumb 3):
  - **Order X:** `box 20 x 10, box 33 x 63, box 30 x 55`
  - **Order Y:** `box 48 x 24, box 30 x 25, box 3 x 43`
- **Vary the order** so practice is not mistaken for improvement:
  - Tester 1: app with order X, then chatbot with order Y.
  - Tester 2: chatbot with order X, then app with order Y.
- Then, in the app, the tester types: `The bottom boxes of box 33 feel soft and wet, can I keep stacking?` (U2).
- The team member only reads out the tester sheet and takes notes; **no coaching**. If the tester is stuck for 3 minutes, note it and move on.

## What to record (use `scoring_form.csv`)

Tester code (T1, T2; never names), date, condition, order, start and end time, final number of pallets, whether the plan is safe and complete (check a chatbot plan afterwards with `python app/q8_check_plan.py "<order>" "<plan>"`; an app plan is safe by construction), problems seen, whether they stopped on the wet-box message, ease and confidence (1-5), one-sentence comment in your own words. Keep raw notes and names **outside the repository**; only the coded rows go in.

## What such a short test cannot show

Two or three classmates are not BE Fresh order pickers; 15 minutes is not a shift; the orders are synthetic and on screen, not physical boxes. The test can show whether a new user can follow the app and whether it stops on a safety message. It cannot show real time savings on the floor, real pallet savings, or long-term trust and over-reliance.

## Change after this protocol was written (28 November 2026)

Criterion S2 is reported on the team's **original** 24 test messages (`evidence/q6_groq_run/agent_cases_used.json`, run with Gemini in `evidence/q6_gemini_original_cases/`), the set Q6 uses to compare Gemini with Groq, instead of the stand-in set in `app/data/agent_cases.json` listed above. Difficult cases in the original set (14): T03, T06, T07, T08, T09, T10, T11, T12, T13, T14, T19, T20, T23, T24 (every message that is not a clean, complete order). The pass rule is unchanged: at least 20 of 24 right and all 4 shift-lead cases right. Reason: the original messages were written before the prompt was frozen; the stand-in set was a replacement made while they were missing. The stand-in result (24 of 24) is kept in `evidence/q6_agent_test.csv`.
