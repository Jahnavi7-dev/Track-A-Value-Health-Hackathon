# Travel & Expense Reimbursement Policy: DRAFT

> Owner: **Member 1** finalises this on the day (keep it about 2 pages). Rule IDs are fixed; Member 2's code uses them.
> Rules R6, R8 and R10 use the examples given in the Track A brief. The rest are our own; change numbers if you like, but tell Member 2.
> The kickoff twist adds 2–3 rules: append them as **R14, R15, R16**. Never renumber existing rules.

Company: *Fictional Co. Pvt. Ltd.* (synthetic, no real company). Currency: INR. Grades: **G1** (associate), **G2** (senior), **G3** (manager and above).

---

## Section A: Claim form

**R1. Complete claim form.** Every claim must state employee ID, grade, trip purpose, travel start date and travel end date. If any is missing, the claim is marked **NEEDS_INFO**.

**R2. Readable bills.** Every bill must show the vendor name, bill date and total amount. If any of these cannot be read, the claim is **NEEDS_INFO**.

**R3. Bills within the trip.** A bill dated more than 1 day before the travel start or more than 1 day after the travel end is **REJECTED**.

**R4. Submit on time.** Claims must be submitted within 30 days of the latest bill date. Late claims are **REJECTED**.

**R5. No duplicate bills.** A bill with the same vendor, bill number, date and amount as a bill already claimed (in this claim, another claim, or past claims history) is **REJECTED** as a duplicate.

## Section B: Meals

**R6. Daily meal cap.** Meals are reimbursed up to **₹800 per employee per day**, counting all meal bills for that day across all of the employee's claims. If the day's total exceeds ₹800, the claim is **REJECTED**.

**R7. No alcohol.** Bills that include alcoholic beverages are **REJECTED**.

## Section C: Local travel (cabs)

**R8. When cabs are allowed.** Cab fares are reimbursed only for rides starting **after 21:00 (9 pm)**, or for trips **to or from an airport or railway station**. Other cab rides are **REJECTED**.

**R9. Cab ride cap.** A single cab ride above **₹1,500** is **REJECTED**.

## Section D: Hotels

**R10. Hotel rate.** Hotel stays above **₹4,000 per night** need a prior approval ID on the claim form. Without one, the claim is **NEEDS_INFO**.

**R12. GST invoice for hotels.** Hotel bills above ₹1,000 must show a valid GST number. If it is missing, the claim is **NEEDS_INFO**.

## Section E: Train travel

**R11. Train class by grade.** G1 may travel up to **3A**; G2 and G3 up to **2A**. **1A** needs a prior approval ID. Travel above entitlement without approval is **REJECTED**.

## Section F: Unclear bills

**R13. Unclear total.** If a bill shows more than one possible total (e.g. a subtotal and a total that disagree, or a handwritten correction) and the payable amount cannot be determined, the claim is **NEEDS_INFO**.

---

## Section G: How decisions are made

- Every decision cites **exactly one** rule (the highest in precedence: missing information → duplicate → rejections → caps → approvals). All other rules that fired are recorded in the audit log.
- A claim is **APPROVED** only if no rule above fires.
- Every decision is stored with an audit record: the rule hits, a hash of the input, who decided (engine/API), and when.

## Section H: Kickoff additions (fill in on the day)

**R14.** _(e.g. Weekend claims need a manager note → NEEDS_INFO without one)_

**R15.** _…_

**R16.** _…_
