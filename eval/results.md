# Evaluation results (Week 4, in progress)

Systems:
- **baseline**: one Opus call for the whole deck
- **no_critic**: the multi-agent first pass (before the Critic)
- **full**: the multi-agent system with the Critic and the retry loop

## Coverage of hand-written key points

The judge is Haiku. It gives one verdict per key point, and the score is the share of all points covered.
"Checked" is the score after I read every "not covered" verdict against the explanation.

| Deck | Points | System | Judge | Checked | Words / slide | Pipeline cost |
|---|---|---|---|---|---|---|
| Introduction to ML (easy) | 16 | baseline | 94% | 94%* | ~85 | $0.29 |
| | | no_critic | 100% | 100% | ~300 | — |
| | | full | 100% | 100% | ~300 | $0.69 |
| Planning: Delete-Relaxation (hard, 4 walkthroughs) | 62 | baseline | 98% | 100% | 101 | $0.68 |
| | | no_critic | 98% | 100% | 291 | — |
| | | full | 100% | 100% | 291 | $1.97 |

\* The ML baseline miss came from a wrong key point (slide 6), which I fixed afterwards.

Judge cost: $0.003 (ML) and $0.012 (Planning).

### Findings
- **Negative result: coverage does not separate the systems.** A strong model covers the
  main ideas even in a single call, on an easy deck and on a hard one.
  The hard deck includes the exam answers hmax = 4 and hadd = 13.
- **The Critic changed nothing on coverage.** no_critic and full are equal after the manual check.
- **The multi-agent system writes ~2.9x more per slide and costs ~2.9x more** (Planning).
  The open question is whether the extra text is correct. Faithfulness measures that.
- **Judge errors:** 2 of 186 Planning verdicts were wrong, both false "not covered".
  Both were cases where the explanation clearly stated the point. A manual check of the
  misses is needed before reporting a number.
- **Key points must come from the slide, not from general knowledge.** One wrong point
  (ML slide 6) penalized a correct explanation.

## Faithfulness

The judge is Sonnet 5.5, which is neither the explainer (Opus) nor the Critic (Haiku).
It sees exactly what the explainer saw: text, step images, the map and the depends_on slides.
It lists claims of three kinds:
- **contradiction**: disagrees with the slide
- **wrong**: not on the slide, and false
- **added**: not on the slide, but correct background

Errors are contradiction + wrong. Additions are counted apart, because they are correct teaching.
"Checked" is my reading of every error the judge reported, against the slide images.

### Planning: Delete-Relaxation (36 slides)

| System | Words | Judge errors | Checked errors | Correct additions | Additions / 100 words |
|---|---|---|---|---|---|
| baseline | 5192 | 3 | **1-2** (slide 34; slide 13 borderline) | 35 | 0.67 |
| no_critic | 14646 | 4 | **0** | 86 | 0.59 |
| full | 14665 | 12 | **1** (slide 20) | 87 | 0.59 |

Judge cost: $1.28 per run (3 systems).

### Introduction to ML (11 slides), judge with the `fine` fix

| System | Words | Judge errors | Checked errors | Correct additions | Additions / 100 words |
|---|---|---|---|---|---|
| baseline | 1629 | 2 | **1** (slide 11: wrong co-author) | 14 | 0.86 |
| no_critic | 4593 | 1 | **1** (slide 5: "each tick is 100x", true for one of the two plots) | 28 | 0.61 |
| full | 4600 | 1 | **1** (the same slide 5 claim; the Critic missed it) | 28 | 0.61 |

Judge cost: $0.55. Judge precision after the fix: 4 of 5 errors real (80%), up from 3 of 19 (15%).
The one false error comes from the judge's context: it sees only the `depends_on` slides, so the
baseline's correct reference to slide 3 (it saw the whole deck) looked unsupported.

### Findings
- **All three systems are nearly error-free on a hard deck:** 0-2 real errors in 36 slides. on a hard deck:** 0-2 real errors in 36 slides.
- **The Critic had nothing to fix** (no_critic: 0 real errors). On this deck it added cost, not quality.
  Together with coverage, there is no measured benefit of the Critic yet.
- **The extra length is correct teaching, not invention.** The multi-agent system adds
  ~2.5x more correct background (86 vs 35) at the same rate per 100 words.
  The ~2.9x cost buys depth, not accuracy.
- **The raw judge is unreliable on errors: about 15% precision** (3 real of 19 reported).
  Most false errors were on the walkthrough slides (14-15 images each). The judge listed a
  claim as an error and cleared it in the same entry ("matches, no error").
  - Run 1 (no thinking) also counted correct background as errors. Fix: thinking + the
    `added` kind.
  - Run 2 still had self-cleared errors. Fix: `slide_shows` before `kind`, and a `fine` kind
    that the code drops.
- An LLM judge needs a manual check of its errors before its numbers are reported.
- **Across both decks, the Critic caught no real error** (ML slide 5 passed it; Planning had none to catch).
