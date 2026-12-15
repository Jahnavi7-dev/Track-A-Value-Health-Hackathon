# Travel & Expense Reimbursement Policy

**Version 1.0** · Rule IDs are stable and referenced by the decision engine. New rules are appended (R14, R15, …); existing rules are never renumbered.

Company: *Fictional Co. Pvt. Ltd.* (synthetic, no real company). Currency: INR. Grades: **G1** (associate), **G2** (senior), **G3** (manager and above).

---

## Section A: Claim form

**R1. Complete claim form.** Every claim must state employee ID, grade, trip purpose, travel start date and travel end date. If any is missing, the claim is marked **NEEDS_INFO**.

**R2. Readable bills.** Every bill must show the vendor name, bill date and total amount. Cab bills must also show the ride start time. If any of these cannot be read, the claim is **NEEDS_INFO**.

**R3. Bills within the trip.** A bill may be dated from 1 day before the travel start up to 1 day after the travel end, both days included. A bill dated outside that window is **REJECTED**.

**R4. Submit on time.** Claims must be submitted within 30 days of the latest bill date. Exactly 30 days is on time; 31 days or more is late. Late claims are **REJECTED**.

**R5. No duplicate bills.** A bill with the same vendor, bill number, date and amount as a bill already claimed (earlier in this claim, in an earlier claim, or in past claims history) is **REJECTED** as a duplicate. The first copy received is the original; every later copy is the duplicate.

## Section B: Meals

**R6. Daily meal cap.** Meals are reimbursed up to **₹800 per employee per day**. The day's total counts this claim's meal bills, the meal bills on the employee's **earlier** claims (claims are ordered by submission date, then claim ID) and the employee's meals in past claims history. Duplicate bills are not counted. Earlier bills count whether or not their claim was approved. If the day's total exceeds ₹800, the claim is **REJECTED**; exactly ₹800 is within the cap.

**R7. No alcohol.** Bills that include alcoholic beverages are **REJECTED**. A bill that does not show whether alcohol was bought is treated as having none.

## Section C: Local travel (cabs)

**R8. When cabs are allowed.** Cab fares are reimbursed only for night rides, starting **strictly after 21:00 and no later than 05:59** (21:01–05:59; a ride at exactly 21:00 is not a night ride), or for trips **to or from an airport or railway station** at any time. Other cab rides are **REJECTED**.

**R9. Cab ride cap.** A single cab ride above **₹1,500** is **REJECTED**.

## Section D: Hotels

**R10. Hotel rate.** Hotel stays above **₹4,000 per night** need a prior approval ID on the claim form. Without one, the claim is **NEEDS_INFO**.

**R12. GST invoice for hotels.** Hotel bills above ₹1,000 must show a valid GST number. If it is missing, the claim is **NEEDS_INFO**.

## Section E: Train travel

**R11. Train class by grade.** Classes rank **SL < 3A < 2A < 1A**; **CC** counts as 3A and **EC** counts as 2A. G1 may travel up to **3A**; G2 and G3 up to **2A**. With a prior approval ID on the claim form, any class is allowed. Travel above entitlement without approval is **REJECTED**.

## Section F: Unclear bills

**R13. Unclear total.** If a bill shows more than one possible total (e.g. a subtotal and a total that disagree, or a handwritten correction) and the payable amount cannot be determined, the claim is **NEEDS_INFO**.

---

## Section G: How decisions are made

**R0. All rules passed.** A claim is **APPROVED** only if no other rule fires. An approval always cites R0.

Every decision cites **exactly one** rule, the first that fired in this order:

1. **Unreadable or missing data:** R1, R2, R13, R15 (NEEDS_INFO)
2. **Duplicate:** R5 (REJECT)
3. **Rule violations:** R3, R4, R7, R8, R9, R11, R16, R6 (REJECT)
4. **Missing documents:** R10, R12, R14 (NEEDS_INFO)
5. **Nothing fired:** R0 (APPROVE)

Why this order: a claim we cannot read cannot be judged, so missing data comes first. A rule violation is final, so it outranks a missing document that could still be supplied.

All other rules that fired are recorded in the audit log. Every decision is stored with an audit record: the rule hits, a hash of the input, who saved it (`api` or `batch`), and when.

## Section H: Additional rules (v1.1)

These three rules were added to version 1.0 at the start of the build. Existing rules were not renumbered.

**R14. Weekend manager note.** A bill dated on a Saturday or Sunday needs a manager's note on the claim form explaining the business need. If any such bill has no note, the claim is **NEEDS_INFO**.

**R15. Claims in INR only.** Every bill must be in Indian rupees (INR); all limits in this policy are in INR. If any bill is in another currency, the claim is **NEEDS_INFO** until it is resubmitted in INR.

**R16. Hotel nights within the trip.** The number of hotel nights on a bill cannot exceed the nights in the trip (travel end date minus travel start date) plus one, matching the one-day tolerance of R3 (for example, arriving the evening before). A same-day trip therefore allows one night. Nights beyond that are **REJECTED**.
