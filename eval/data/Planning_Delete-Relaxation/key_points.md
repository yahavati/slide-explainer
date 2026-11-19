# Key points: Planning_Delete-Relaxation

Write 2-4 key points under each teaching slide, one per "- " line.
Leave a slide empty if it has nothing to learn (title, agenda).

## Slide 1

- 

## Slide 2

- 

## Slide 3

- Planning = choosing a sequence of actions that takes the world from a start state to a goal while respecting constraints
- Greedy rules break on long, constrained tasks (dead ends, backtracking, missed constraints)
- Planning is goal-directed, multi-step, constraint-aware, explainable and reusable (same model, new start/goal)

## Slide 4

- 

## Slide 5

- A deterministic planning task is a 4-tuple <V, I, A, G>: state variables, initial state, actions, goal formula
- The goal is usually a partial assignment to the variables

## Slide 6

- 

## Slide 7

- In a planning language the model is represented implicitly, in a declarative language
- The language has two roles: specification (states, actions, goal) and computation (reveals structure like dependencies and reachability)
- The language affects what planners can exploit (heuristics, relaxations)

## Slide 8

- 

## Slide 9

- STRIPS: a state is a set of facts (atoms); each operator has preconditions, add effects and delete effects
- An operator is applicable when pre(o) is a subset of s; the result is (s minus del(o)) union add(o)
- A plan is a sequence of operators from I that reaches a state containing G
- On(x, y) with variables is a predicate schema; On(A, B) with objects is an atom
- STRIPS delete-relaxation is the source of the hmax, hadd and hFF heuristics

## Slide 10

- Blocks World: a robot arm rearranges labeled blocks into a target configuration
- Atoms: On(x,y), OnTable(x), Clear(x), Holding(x), HandEmpty
- Four operators: Pickup, Putdown, Unstack, Stack, each with pre / add / del lists

## Slide 11

- Example: from C on A with B on the table, reach the tower A on B on C
- The plan Unstack(C,A), Putdown(C), Pickup(B), Stack(B,C), Pickup(A), Stack(A,B) reaches the goal
- Each step updates the state by removing the delete list and adding the add list

## Slide 12

- 

## Slide 13

- FDR: each variable takes exactly one value from a finite domain, so states are compact and mutex by design
- FDR task <V, D, O, I, G>; an operator has pre (partial assignment) and eff (value updates)

## Slide 14

- 

## Slide 15

- A domain describes how the world can be described and how it can change, independent of a specific task
- A domain contains types, a state description language, action schemas, global constraints and optional costs
- A domain has no objects, initial state or goal; those belong to the problem
- One domain serves many problems and separates world knowledge from instance data

## Slide 16

- A problem picks a specific situation inside a domain: objects, initial state and goal condition

## Slide 17

- 

## Slide 18

- A domain-independent planner takes a domain file and a problem file and finds a plan
- It uses general search (BFS, A*, GBFS) with heuristics derived from the model itself
- It is reusable and easy to compare, but often slower than a hand-tuned solver for one domain

## Slide 19

- PDDL describes a domain file (predicates/types + action schemas) and a problem file (objects + initial state + goal)
- A planner reads PDDL, translates it to its internal representation and searches for a plan
- PDDL uses Lisp-like prefix syntax for formulas

## Slide 20

- Examples of general planners: FF / Metric-FF, Fast Downward, ENHSP, LPG, and SAT/compilation planners

## Slide 21

- 

## Slide 22

- A domain-dependent solver is customized for one domain to be very fast there
- It can use a successor function that prunes bad moves, domain-specific heuristics, control rules and macros

## Slide 23

- The course's Rust solver: one module per domain, JSON input, and an LLM-generated heuristic per instance
- Its pipeline: JSON input, domain module (state model + successors), LLM heuristic, search engine (A*/GBFS) returns a plan

## Slide 24

- 

## Slide 25

- A heuristic h(s) is a fast estimate of the remaining cost from s to a goal, used to choose which state to expand
- Computing exact h*(s) is PSPACE-hard, because it would answer 'is there a plan with at most k steps?'
- Delete-relaxation ignores delete effects: once a fact is true it stays true, which removes negative interactions
- h+ is the optimal cost in the delete-relaxed task; it is admissible (h+ <= h*) but computing it is NP-complete

## Slide 26

- 

## Slide 27

- The Relaxed Planning Graph (RPG) has alternating fact and action layers in which facts only accumulate
- Construction: F0 = I; A_k = actions whose preconditions are in F_k; F_k+1 = F_k plus their add effects; stop when G is in F_k or at a fixpoint
- If the goals are unreachable in the RPG, the real task has no plan either
- The level heuristic l(s) is the first layer that contains all goals; l(s) <= h+(s) under unit costs
- In the Moed A 2025 example, all four goals first appear in layer F4

## Slide 28

- Because h* is PSPACE-hard and h+ is NP-complete, we derive fast heuristics from the polynomial-time RPG

## Slide 29

- 

## Slide 30

- hmax: cost(action) = 1 + max over its preconditions; cost(fact) = min over its achievers; hmax = max over goal costs
- hmax pays only for the hardest single goal, assuming subgoals do not interact
- hmax is admissible: hmax <= h+ <= h*, and under unit costs hmax equals the level heuristic
- In the Moed A 2025 example, hmax = 4

## Slide 31

- hadd: cost(action) = 1 + sum of its precondition costs; hadd = sum of the goal costs
- hadd can overcount shared work, so it is typically not admissible (h+ <= hadd)
- In the Moed A 2025 example, hadd = 13

## Slide 32

- hFF extracts one relaxed plan greedily from the RPG and counts its actions
- hFF shares actions between subgoals, reducing the overcounting of hadd; h+ <= hFF
- hFF is fast (polynomial) but inadmissible in general

## Slide 33

- hFF first builds the RPG; if the goals are not reachable it returns infinity, otherwise it marks the goals

## Slide 34

- Extraction justifies marked nodes backwards: a marked action marks its preconditions; a fact with one predecessor uses it; a fact with an idle arc marks the previous-layer fact; otherwise a predecessor action is chosen greedily
- hFF is the number (or total cost) of the actions added to the relaxed plan

## Slide 35

- In the Moed A 2025 example, extraction backward from the goals selects a5, a2, a4 and a1
- The extracted relaxed plan has 4 actions

## Slide 36

- 
