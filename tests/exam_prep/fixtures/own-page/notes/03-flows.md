# §3 Flows

A flow sends units along a network's edges from a source to a sink. [§4 Cuts](#sec-4) bounds it from above.

## 3.1 Networks {#sec-3-networks}

**Depth:** Use

A **network** is a directed graph with a source s, a sink t and a capacity on each edge [D9 p.2].

A **flow** gives each edge a value from 0 to its capacity, and every node but s and t passes on all it takes in [D9 p.3].

> **Pitfall:** {.rv} A flow's value counts the edges leaving s; an edge into s takes value away.

**How it's tested:** check a flow against the capacities. Practice: [HW2 Q1].

## 3.2 Must know {#sec-3-must-know}

- **Flow rule:** in equals out at every node but s and t ([§3.1](#sec-3-networks))
