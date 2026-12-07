# Memo: running the fraud-alert system for a quarter

**For:** the fraud-operations manager · **From:** the fraud analytics project · **Status:** draft for your review

All data in this project is **simulated** (a public generator of card payments); nothing
here describes real customers. Every number below comes from `docs/phase8_results.md`,
where the method and the checks are written down.

**The question.** If we run the fraud model on live payments for three months, does it
find the fraud fast enough, can the team keep up with the fraud alerts, and what can go
wrong?

**What we did.** We replayed the last quarter of the data (October to December 2020) day by
day, as if live: each payment was scored when it arrived, the outcome ("was it fraud?")
became known only 14 days later, and the system watched itself for problems and tried to
replace the model with a newer one at fixed dates. All rules were written down and
published before the replay started.

**Three facts.**
1. **It finds the fraud.** Of the 936 fraudulent payments, 800 of 936 raised a fraud
   alert. Every one of the 93 fraud episodes (a stolen card being used) was caught, 81.7%
   of them on the very first fraudulent payment. Money lost before the first fraud alert:
   $9,141.73, which is 1.9% of the money in those episodes.
2. **The team can keep up.** The model raised 969 fraud alerts in 92 days. The busiest day
   had 37 and the busiest week averaged 17.7 a day; at 12 reviews a day the waiting line
   never went above 55 (our alarm limits are 21 a day and 100 waiting). No alarm fired
   during the quarter, only warnings: one predicted in advance (December spending), one
   not (shorter gaps between a card's payments in December).
3. **A new model is swapped in only when it is at least as good.** With outcomes known
   after 14 days, two newer models passed every check and were swapped in.

**What can go wrong (please read).**
- **Slow cases.** The slowest tenth of fraud episodes took up to 9.84 hours to the first
  fraud alert, against 1.27 hours in the earlier quarter we used for tuning.
- **Fraudsters who adapt.** We tested five ways a fraudster could change behaviour. All
  five hurt badly: moving fraud to daytime cut the share caught from 0.855 to 0.497,
  switching to low-risk shop types to 0.326, and splitting payments into small amounts to
  0.153 (below $136.33) or 0.139 (below $50); all three together to 0.012. Our automatic
  monitoring did **not** notice any of these attacks; only the delayed outcomes would.
- **Model updates depend on how fast outcomes arrive.** With outcomes after 30 days instead
  of 14, neither newer model was swapped in (one missed by 0.0018).
- **No real cost data**, and the analyst notes written by the language model were checked
  by code but not read by a person.

**Recommendation.** Run the model at its current setting with the current team of 12
reviews a day. In addition: (1) add simple controls against split payments (several small
payments on one card in a short time), because the model alone does not stop them;
(2) push for outcomes within 14 days, because slower outcomes stop model updates and hide
attacks; (3) review the slow cases each month.

**What would change this advice.** A rise in the waiting line towards the alarm limit of
100, a drop in the share of fraud caught once outcomes arrive, or real cost data that
makes reviewing more fraud alerts worth it.
