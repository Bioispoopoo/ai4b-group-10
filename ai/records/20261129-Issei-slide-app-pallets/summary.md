# 20261129-Issei-slide-app-pallets

## Human direction

- [T1] [T2] [T3] Issei directed the work; their words are in evidence.json.

## Agent choices and execution

- The slide's pallet number now comes from the full app flow (picker message, AI agent, planner) on the 30 held-out Q6 orders, 6.4 against 9.7 per order (evidence/q6_planning_test.csv), instead of the planner alone on 200 orders (5.6 against 8.2), as Issei chose. make_slide.py reads the new columns and labels it 'full app vs rule of thumb (30 test orders)'; slide.html, .png and .pdf are re-rendered, and the same number is updated in the Q10 pitch outline of FINAL_ANSWER.ipynb. The other three numbers are unchanged. (executed by claude-opus-5-5)
