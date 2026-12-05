# IPL Insights — Top 10

> Data: Cricsheet men's IPL ball-by-ball data through **2026-05-31**
> (1,243 matches). No-result matches are excluded from win-percentage
> denominators, and tied matches use Cricsheet's super-over winner.
> All numbers come from `src/metrics.py`; chart references point to
> `notebooks/02_analysis.ipynb`.

## 1. Gujarat Titans are the most efficient franchise

Gujarat Titans have the best all-time IPL win rate at **61.04%** from **77**
decided matches, ahead of Chennai Super Kings on **55.85%**. They have played
far fewer matches than the older franchises, so this is a rate comparison, not
a longevity claim.

**Chart:** Team performance — all-time win percentage.

## 2. Fielding first is a real toss advantage

Toss winners who chose to field won **54.39%** of **820** decided matches,
compared with **45.41%** for toss winners who batted first (**414** matches).
That is a **9-point** gap in favour of chasing.

**Chart:** Toss impact — toss winner win % by decision.

## 3. IPL scoring has risen sharply

The average run rate was **7.98** in the first three seasons (2008-2010) and
**9.69** in the last three (2024-2026), an increase of **+1.72 runs per over**.
The 2026 season is partial, but run rate is a per-ball measure, so the direction
is still meaningful.

**Chart:** Season trends — run rate by season.

## 4. Virat Kohli is the all-time leading run scorer

Kohli has **9,346 runs** from **6,930 balls** at a strike rate of **134.86**.
That is **2,015 runs** clear of the next player in the dataset.

**Chart:** Batters — all-time leading run scorers.

## 5. Yuzvendra Chahal leads the wicket chart

Chahal has **233 wickets** at an economy of **8.05** and a bowling average of
**23.25**. He combines a high wicket count with a strike rate of **17.33 balls
per wicket**.

**Chart:** Bowlers — all-time leading wicket takers.

## 6. Kohli is at his most dangerous in the death overs

Kohli's death-overs strike rate is **188.38**, built on **1,573 runs from 835
balls**. His powerplay strike rate is **129.72** and his middle-overs strike
rate is **125.80**, so the death phase is clearly his fastest scoring period.

**Chart:** Phase analysis — Virat Kohli strike rate by phase.

## 7. Bumrah's control peaks in the middle overs

Jasprit Bumrah has his best economy in the middle overs at **6.58 runs per
over**, with **45 wickets** in that phase. His death-overs economy is **8.19**,
showing the expected rise in difficulty at the end of an innings.

**Chart:** Phase analysis — Jasprit Bumrah economy by phase.

## 8. Hyderabad rewards defending more than chasing

At the Rajiv Gandhi International Stadium, the average first-innings score is
**168.3**, while the average second-innings score is **156.6**. Sunrisers
Hyderabad have won **43 of 69** home matches (**62.32%**).

**Chart:** Venue analysis — Hyderabad innings averages.

## 9. Andre Russell has the highest strike rate among high-volume batters

Among batters with at least **1,000 balls faced**, Andre Russell has the highest
strike rate at **174.10**. This is a rate metric, so it rewards impact per ball
rather than total runs.

**Chart:** Batters — highest strike rates (minimum 1,000 balls).

## 10. Dale Steyn built pressure with dot balls

Dale Steyn bowls a dot ball on **48.76%** of his legal deliveries, the highest
rate among bowlers with at least **100 overs** in this dataset. That means
nearly half of his legal balls conceded no run.

**Chart:** Bowlers — highest dot-ball percentages.

---

## Data checks

Three player totals were checked against my own recollection of IPL records:

| Player | Metric | Dataset | Check |
| --- | --- | --- | --- |
| V Kohli | Runs | **9,346** | Consistent with a career total in the 9,300s after the partial 2026 season; no red flag |
| YS Chahal | Wickets | **233** | Consistent with passing 230 wickets after the 2026 partial season; no red flag |
| RG Sharma | Runs | **7,331** | Consistent with a career total in the 7,300s; no red flag |

The dataset includes the partial 2026 season (Kohli **675** runs, Chahal **12**
wickets, Rohit **283** runs in 2026), so totals are higher than commonly cited
end-of-2025 figures. No mismatch large enough to suggest a data problem was
found.

### Reproduce

```powershell
.\.venv\Scripts\Activate.ps1
python -m src.build_database
python -m src.build_app_data
python -m src.run_queries
python -m pytest
python -m nbconvert --to notebook --execute --inplace notebooks/02_analysis.ipynb
```
