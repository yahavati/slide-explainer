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
It lists contradicted and unsupported claims.
Scores: the share of clean slides, and problems per 100 words (so length is not rewarded or punished).

Not run yet.
