# §1 Counting

Counting asks how many objects fit a description. It builds on nothing earlier, and [§2 Graphs](#sec-2) uses it to count edges.

## 1.1 Sums of a range {#sec-1-sums}

Adding a long run of integers one by one is slow. Pairing the two ends gives the sum in one multiplication.

A **range** is every integer from a to b, inclusive [D1 p.3].

Take the range 1 to 4, written forwards and backwards:

| Forwards | Backwards | Pair |
| --- | --- | --- |
| 1 | 4 | 5 |
| 2 | 3 | 5 |
| 3 | 2 | 5 |
| 4 | 1 | 5 |

Step 1: Each row is one term, so 1 to 4 has \(4 - 1 + 1 = 4\) rows.
Step 2: Every pair is the first term plus the last, \(1 + 4 = 5\).
Step 3: The Pair column adds to \(4 \times 5 = 20\) and counts each term twice, so the sum is \(20 / 2 = 10\).

Put letters for the numbers: a for 1, b for 4. The rows are \(b - a + 1\), each pair is \(a + b\), and the **sum of the first n integers** is the case a = 1, b = n [D1 p.4]:

\[ \sum_{i=1}^{n} i = \frac{n(n+1)}{2}. \]

> **In short:**
> | Range | Sum |
> | --- | --- |
> | 1 to n | \(\frac{n(n+1)}{2}\) |
> | a to b | \(\frac{(b - a + 1)(a + b)}{2}\) |
>
> - **Letters:** a is the first term, b the last, n the number of terms when a is 1.
> - **Trap:** a to b has \(b - a + 1\) terms, not \(b - a\): 3 to 7 has 5.

**How it's tested:** compute a sum and show the pairing. Practice: [HW1 Q1a].

> **Worked example 1.1: Summing 3 to 7** {#ex-1-range .rv}
> Setup: the range 3 to 7.
> Step 1: 5 terms.
> Step 2: \(3 + 7 = 10\).
> Step 3: \(5 \times 10 / 2 = 25\).
> **Result:** 25.
> **Conclusion:** the pairing rule needs only the count and the two ends.

## 1.2 Three counting rules {#sec-1-rules}

- a) **Product:** independent choices multiply [D1 p.6]. {#set-rules-a}
- b) **Sum:** disjoint cases add. {#set-rules-b}
- c) **Bijection:** count an easier set that matches one to one. {#set-rules-c}

Choose the rule by the shape of the description: "and" multiplies ([rule a](#set-rules-a)), "or" adds ([rule b](#set-rules-b)).

| Description | Rule | Count |
| --- | --- | --- |
| a 3-letter code over 26 letters | product | \(26^3 = 17576\) |
| a code of 1 or 2 digits | sum | \(10 + 100 = 110\) |

> **Pitfall:** {.rv} Adding cases that overlap counts their overlap twice; the sum rule needs *disjoint* cases.

## 1.3 Must know {#sec-1-must-know}

- **Range sum:** sum any range from its two ends ([§1.1](#sec-1-sums))
- **Three rules:** pick the rule a description calls for ([§1.2](#sec-1-rules))
