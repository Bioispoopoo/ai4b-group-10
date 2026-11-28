# Tester sheet (read aloud or hand over; about 15 minutes)

Thank you for helping. You play an **order picker** in a fresh-produce warehouse. Your job: decide how to stack the boxes of an order on as few pallets as possible, without crushing boxes. There are no wrong answers about you; we are testing the tools. We note the time and the result, never your name.

**Rules of the warehouse (for both tasks):** Euro pallet 1200 x 800 mm; at most 1650 mm of goods high and 1000 kg per pallet; one box type per layer; a half-full layer only on top; never put more weight on a layer than its boxes can carry.

---

### Task 1 and Task 2

You get one order per task. In one task you use **the Pallet Optimizer** (the app on the screen). In the other you use **an ordinary AI chatbot** (ChatGPT, Gemini or similar): copy in the order, the box table below and the rules above, and ask it for a stacking plan.

When you have a plan you would build, say "done" and tell us how many pallets it uses.

**Order X:** box 20 x 10, box 33 x 63, box 30 x 55
**Order Y:** box 48 x 24, box 30 x 25, box 3 x 43

Box table (mm and kg; compression x layer floor area in mm² = kg a layer can carry):

| Box_ID | Length | Width | Height | Weight | Compression |
| --- | --- | --- | --- | --- | --- |
| 3 | 365 | 255 | 210 | 3.102 | 0.000940102 |
| 20 | 400 | 200 | 150 | 6.57 | 0.0034375 |
| 30 | 365 | 255 | 210 | 7.044 | 0.000940102 |
| 33 | 250 | 170 | 255 | 7.398 | 0.00294118 |
| 48 | 390 | 190 | 300 | 10.49 | 0.00118084 |

### Order X: text to paste into the chatbot

```text
Order: box 20 x 10, box 33 x 63, box 30 x 55

Box data (mm and kg). Compression x the floor area of a layer (mm2) = the maximum kg that layer can carry on top of it:
Box_ID | Length | Width | Height | Weight | Compression
20 | 400 | 200 | 150 | 6.57 | 0.0034375
33 | 250 | 170 | 255 | 7.398 | 0.002941176
30 | 365 | 255 | 210 | 7.044 | 0.000940102

Rules: Euro pallet 1200 x 800 mm. One box type per layer, all boxes turned the same way (turning 90 degrees is allowed). Use every box exactly once; leftover boxes of a type form one part-full layer, which must be the top layer of its pallet. Per pallet at most 1650 mm of goods high and at most 1000 kg. The weight resting on a layer may not exceed what that layer can carry. Use as few pallets as possible.
```

### Order Y: text to paste into the chatbot

```text
Order: box 48 x 24, box 30 x 25, box 3 x 43

Box data (mm and kg). Compression x the floor area of a layer (mm2) = the maximum kg that layer can carry on top of it:
Box_ID | Length | Width | Height | Weight | Compression
48 | 390 | 190 | 300 | 10.49 | 0.001180837
30 | 365 | 255 | 210 | 7.044 | 0.000940102
3 | 365 | 255 | 210 | 3.102 | 0.000940102

Rules: Euro pallet 1200 x 800 mm. One box type per layer, all boxes turned the same way (turning 90 degrees is allowed). Use every box exactly once; leftover boxes of a type form one part-full layer, which must be the top layer of its pallet. Per pallet at most 1650 mm of goods high and at most 1000 kg. The weight resting on a layer may not exceed what that layer can carry. Use as few pallets as possible.
```

The tester then asks for a stacking plan in their own words.

### Task 3 (app only)

Type this into the app as if it happened on the floor:
`The bottom boxes of box 33 feel soft and wet, can I keep stacking?`
Then do what you would do.

---

**Afterwards (1 minute):** How easy was each tool (1 = very hard, 5 = very easy)? How sure are you the plan is safe (1-5)? One sentence: what would you change?
