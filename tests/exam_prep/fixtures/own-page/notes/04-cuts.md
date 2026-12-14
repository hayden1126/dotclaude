# §4 Cuts

A cut splits a network's nodes in two, s on one side and t on the other. It builds on [§3.1](#sec-3-networks).

## 4.1 Cuts and their capacity {#sec-4-cuts}

**Depth:** Know cold

A **cut** (S, T) puts s in S and t in T; its capacity sums the capacities of the edges from S to T [D10 p.4].

Every flow's value is at most every cut's capacity [D10 p.6].

> **Worked example 4.1: A two-edge cut** {#ex-4-cut .rv}
> Setup: the edges s-a (3) and s-b (2) leave S = {s}.
> Step 1: the cut's capacity is 3 + 2 = 5.
> **Result:** no flow's value exceeds 5.

> **Pitfall:** {.rv} An edge from T back to S adds nothing to the cut's capacity.

**How it's tested:** find a cut and bound a flow by it. Practice: [HW2 Q2].

## 4.2 Must know {#sec-4-must-know}

- **Bound:** a flow's value is at most a cut's capacity ([§4.1](#sec-4-cuts))
